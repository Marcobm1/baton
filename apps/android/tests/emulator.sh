#!/usr/bin/env bash
# The app on an emulator, on a runner of GitHub Actions. Each part has an emulator of its own, so they run side by side:
#   fake     against tests/fake_huo.py
#   real     against the Huo of this checkout, with the photos
#   outside  what only the outside can do: a VPN, starting the phone again, a new version over the old one
# Usage: emulator.sh <part> <folder with app.apk, tests.apk and newer.apk> <folder for the results>
set -euo pipefail

part=$1
apks=$(realpath "$2")
mkdir -p "$3"
out=$(realpath "$3")
here=$(realpath "$(dirname "$0")")
image="system-images;android-37.0;google_apis;x86_64"
app=io.github.marcobm1.huo.debug
tools=$ANDROID_HOME/cmdline-tools/latest/bin
export PATH=$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH
# Where avdmanager writes and where the emulator looks are not the same on every image of the runner.
export ANDROID_AVD_HOME=$RUNNER_TEMP/avd ANDROID_USER_HOME=$RUNNER_TEMP/android
mkdir -p "$ANDROID_AVD_HOME" "$ANDROID_USER_HOME"
failed=0

step() { echo "::group::$1"; }
over() { echo "::endgroup::"; }
wrong() { echo "::error::$1"; failed=1; }

booted() {
  timeout 300 adb wait-for-device
  for _ in $(seq 150); do
    if [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; then
      # "Completed" is when all its apps begin at once: a finger or a window started then can be lost.
      timeout 120 adb shell am wait-for-broadcast-idle > /dev/null || echo "still busy after two minutes"
      return 0
    fi
    sleep 2
  done
  echo "the emulator did not start"; tail -50 "$out/emulator.log"; exit 1
}

# The phone reaches the runner by its own localhost: a page there counts as safe, as one of his https does.
wires() { for port in 8787 8790 8791; do adb reverse "tcp:$port" "tcp:$port" > /dev/null; done; }

serve() { # serve <port> <log> <command…>
  local port=$1 log=$2; shift 2
  "$@" > "$out/$log.log" 2>&1 &
  curl --silent --show-error --fail --retry 40 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$port/healthz" || { cat "$out/$log.log"; exit 1; }
  echo
}

tests() { # tests <class or class#method> <name of the log>
  adb shell am instrument -w -e class "io.github.marcobm1.huo.$1" "$app.test/androidx.test.runner.AndroidJUnitRunner" | tee "$out/$2.txt"
  grep -q '^OK (' "$out/$2.txt"
}

step "the emulator"
yes | "$tools/sdkmanager" --licenses > /dev/null || true
"$tools/sdkmanager" --install emulator platform-tools "$image" | grep -v '%' || true
echo no | "$tools/avdmanager" create avd --force --name huo --package "$image" --device pixel_7
printf 'hw.keyboard=no\nhw.ramSize=4096\ndisk.dataPartition.size=6G\n' >> "$ANDROID_AVD_HOME/huo.avd/config.ini"
for program in "$ANDROID_HOME"/emulator/qemu/linux-x86_64/qemu-system-x86_64*; do
  LD_LIBRARY_PATH=$ANDROID_HOME/emulator/lib64:$ANDROID_HOME/emulator/lib64/qt/lib ldd "$program" | grep 'not found' || true
done
emulator -version | head -1
emulator -avd huo -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect > "$out/emulator.log" 2>&1 &
booted
adb shell getprop ro.build.fingerprint
for scale in window_animation_scale transition_animation_scale animator_duration_scale; do adb shell settings put global $scale 0; done
adb shell settings put secure immersive_mode_confirmations confirmed
# "Pixel Launcher isn't responding" came once over the question of an installation, on a phone that had just started.
adb shell settings put global hide_error_dialogs 1
adb shell svc power stayon true
adb shell input keyevent 82
adb shell dumpsys webviewupdate | grep -i 'current webview' || true
wires
adb install "$apks/app.apk"
adb install "$apks/tests.apk"
adb logcat -c
adb logcat -v time > "$out/logcat.txt" 2>&1 &
over

case $part in
fake)
  serve 8790 fake-huo python3 "$here/fake_huo.py" 8790 8791 "$apks/newer.apk"
  tests FakeHuoTest fake || wrong "a test against the fake Huo failed"
  ;;

real)
  serve 8787 real-huo python3 "$here/real_huo.py" 8787 "$RUNNER_TEMP/real-huo"
  tests RealHuoTest real || wrong "a test against the real Huo failed"
  ;;

outside)
  serve 8790 fake-huo python3 "$here/fake_huo.py" 8790 8791 "$apks/newer.apk"

  step "whether a VPN counts as the local network of Android 17"
  adb shell appops set "$app.test" ACTIVATE_VPN allow
  adb shell am start "$app.test/io.github.marcobm1.huo.Door"
  sleep 3
  tests LastTest#asks_through_a_vpn vpn || wrong "the question through a VPN was not made"
  adb logcat -d -s HuoTunnel | tee "$out/vpn-log.txt"
  # The proof that the test proves something: the same address of the local network answers to Android's own shell.
  adb shell 'printf "GET /healthz HTTP/1.0\r\n\r\n" | nc -w 5 10.0.2.2 8790' > "$out/vpn-shell.txt" || true
  grep -q '200 OK' "$out/vpn-shell.txt" || wrong "nobody answers in the local network: the test of the VPN says nothing"
  grep -q 'the local network is closed' "$out/vpn-log.txt" || wrong "Android did not close the local network: the test of the VPN says nothing"
  grep -q 'sent to 100.100.100.100' "$out/vpn-log.txt" || wrong "Android stopped the app's question to an address of a VPN"
  adb shell am force-stop "$app.test"
  over

  step "after the phone starts again"
  if tests LastTest#leaves_it_listening before-restart; then
    adb reboot
    sleep 5
    booted
    wires
    curl --silent --data '{"title": "After the restart", "tag": "restart"}' http://127.0.0.1:8790/_test/notice
    seen=no
    for _ in $(seq 60); do
      adb shell dumpsys notification --noredact > "$out/notifications.txt"
      if grep -q 'After the restart' "$out/notifications.txt"; then seen=yes; break; fi
      sleep 2
    done
    echo "seen: $seen"
    [ $seen = yes ] || wrong "no notice after the phone started again"
    adb logcat -v time >> "$out/logcat.txt" 2>&1 &
  else
    wrong "the app was not left listening"
  fi
  over

  step "a new version over this one"
  adb shell input keyevent 82
  tests LastTest#installs_the_new_version install || true       # its process ends with the old version
  # Android closes the app first and puts the new one in its place a moment later.
  for _ in $(seq 30); do
    number=$(adb shell dumpsys package "$app" | grep -o 'versionCode=[0-9]*' | head -1)
    [ "$number" = "versionCode=2" ] && break
    sleep 2
  done
  echo "now: $number"
  [ "$number" = "versionCode=2" ] || wrong "the new version was not installed: $number"
  over
  ;;

*) echo "no part is called $part"; exit 2 ;;
esac

adb pull /data/local/tmp/shots "$out/shots" > /dev/null || echo "no photos"
exit $failed
