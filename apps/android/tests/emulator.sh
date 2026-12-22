#!/usr/bin/env bash
# The app on an emulator, on a runner of GitHub Actions: against a small fake Huo, against the Huo of this checkout, and
# what only the outside can do (start the phone again, put a new version over it).
# Usage: emulator.sh <folder with app.apk, tests.apk and newer.apk> <folder for the results>
set -euo pipefail

apks=$(realpath "$1")
mkdir -p "$2"
out=$(realpath "$2")
here=$(realpath "$(dirname "$0")")
image="system-images;android-37.0;google_apis;x86_64"
app=io.github.marcobm1.huo.debug
tools=$ANDROID_HOME/cmdline-tools/latest/bin
export PATH=$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH
# Where avdmanager writes and the emulator looks is not the same by default on every image of the runner.
export ANDROID_AVD_HOME=$RUNNER_TEMP/avd ANDROID_USER_HOME=$RUNNER_TEMP/android
mkdir -p "$ANDROID_AVD_HOME" "$ANDROID_USER_HOME"
failed=0

step() { echo "::group::$1"; }
over() { echo "::endgroup::"; }
wrong() { echo "::error::$1"; failed=1; }

booted() {
  timeout 300 adb wait-for-device
  for _ in $(seq 150); do
    [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && return 0
    sleep 2
  done
  echo "the emulator did not start"; tail -50 "$out/emulator.log"; exit 1
}

# The phone reaches the runner by its own localhost: a page of it counts as safe there, as his https does.
wires() { for port in 8787 8790 8791; do adb reverse "tcp:$port" "tcp:$port"; done; }

tests() { # tests <class or class#method> <name of the log>
  adb shell am instrument -w -e class "$1" "$app.test/androidx.test.runner.AndroidJUnitRunner" | tee "$out/$2.txt"
  grep -q '^OK (' "$out/$2.txt"
}

step "the emulator"
yes | "$tools/sdkmanager" --licenses > /dev/null || true
"$tools/sdkmanager" --install emulator platform-tools "$image" | grep -v '%' || true
echo no | "$tools/avdmanager" create avd --force --name huo --package "$image" --device pixel_7
printf 'hw.keyboard=no\nhw.ramSize=4096\ndisk.dataPartition.size=6G\n' >> "$ANDROID_AVD_HOME/huo.avd/config.ini"
emulator -version | head -1
emulator -avd huo -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect > "$out/emulator.log" 2>&1 &
booted
adb shell getprop ro.build.fingerprint
for scale in window_animation_scale transition_animation_scale animator_duration_scale; do adb shell settings put global $scale 0; done
adb shell settings put secure immersive_mode_confirmations confirmed
adb shell svc power stayon true
adb shell input keyevent 82
adb shell dumpsys webviewupdate | grep -i 'current webview' || true
over

step "the two Huos"
python3 "$here/fake_huo.py" 8790 8791 "$apks/newer.apk" > "$out/fake-huo.log" 2>&1 &
python3 "$here/real_huo.py" 8787 "$RUNNER_TEMP/real-huo" > "$out/real-huo.log" 2>&1 &
for port in 8790 8787; do
  curl --silent --show-error --fail --retry 40 --retry-delay 1 --retry-connrefused "http://127.0.0.1:$port/healthz" || { cat "$out/real-huo.log"; exit 1; }
done
wires
adb install "$apks/app.apk"
adb install "$apks/tests.apk"
over

adb logcat -c
adb logcat -v time > "$out/logcat.txt" 2>&1 &

step "against the fake Huo"
tests io.github.marcobm1.huo.FakeHuoTest fake || wrong "a test against the fake Huo failed"
over

step "against the Huo of this checkout"
tests io.github.marcobm1.huo.RealHuoTest real || wrong "a test against the real Huo failed"
over

step "whether a VPN counts as the local network of Android 17"
adb shell appops set "$app.test" ACTIVATE_VPN allow
adb root > /dev/null && sleep 3 && adb wait-for-device && wires
adb shell am start-foreground-service "$app.test/io.github.marcobm1.huo.Tunnel" || true
sleep 3
tests io.github.marcobm1.huo.LastTest#asks_through_a_vpn vpn || wrong "the question through a VPN was not made"
adb logcat -d -s HuoTunnel | tee "$out/vpn-log.txt"
grep -q 'sent to 100.100.100.100' "$out/vpn-log.txt" || wrong "Android stopped the app's question to an address of a VPN"
adb shell am force-stop "$app.test"
over

step "after the phone starts again"
if tests io.github.marcobm1.huo.LastTest#leaves_it_listening before-restart; then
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
else
  wrong "the app was not left listening"
fi
over

step "a new version over this one"
adb shell input keyevent 82
adb logcat -v time >> "$out/logcat.txt" 2>&1 &
tests io.github.marcobm1.huo.LastTest#installs_the_new_version install || true       # its process ends with the old version
number=$(adb shell dumpsys package "$app" | grep -o 'versionCode=[0-9]*' | head -1)
echo "now: $number"
[ "$number" = "versionCode=2" ] || wrong "the new version was not installed: $number"
over

adb pull /data/local/tmp/shots "$out/shots" > /dev/null || wrong "there are no photos"
exit $failed
