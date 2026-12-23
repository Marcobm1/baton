#!/usr/bin/env bash
# publish.sh from beginning to end with a pretend `gh` that keeps the release in a folder: nothing leaves this computer.
set -euo pipefail

here=$(realpath "$(dirname "$0")")
work=$(mktemp -d)
mkdir -p "$work/bin" "$work/release"
cat > "$work/bin/gh" <<'GH'
#!/usr/bin/env bash
echo "$*" >> "$WORK/asked"
case "$1 $2" in
  "release view") [ -f "$WORK/made" ] || exit 1; if [ "${4:-}" = --json ]; then ls "$WORK/release"; fi ;;
  "release create") touch "$WORK/made" ;;
  "release download") [ -f "$WORK/release/latest.json" ] || exit 1; mkdir -p "$7"; cp "$WORK/release/latest.json" "$7/" ;;
  "release upload") cp "$4" "$WORK/release/" ;;
  "release delete-asset") rm "$WORK/release/$4" ;;
  *) echo "not known: $*"; exit 1 ;;
esac
GH
chmod +x "$work/bin/gh"
export WORK=$work PATH=$work/bin:$PATH GITHUB_REPOSITORY=nobody/nothing

out() { # out <run> <what the release must hold afterwards>
  echo "apk $1" > "$work/some.apk"
  bash "$here/../publish.sh" "$work/some.apk" "$1" > "$work/said" || { cat "$work/said"; echo "run $1 failed"; exit 1; }
  local held; held=$(ls "$work/release" | tr '\n' ' ')
  [ "$held" = "$2 " ] || { echo "after run $1 the release holds $held, not $2"; exit 1; }
}

out 9 "huo-0.1.9.apk latest.json"
grep -q '^release create android --latest=false' "$work/asked"
out 10 "huo-0.1.10.apk huo-0.1.9.apk latest.json"
out 101 "huo-0.1.10.apk huo-0.1.101.apk latest.json"
out 101 "huo-0.1.10.apk huo-0.1.101.apk latest.json"          # the same run, started again
out 11 "huo-0.1.10.apk huo-0.1.101.apk latest.json"           # an old run, started again
[ "$(grep -c '^release create' "$work/asked")" = 1 ]
[ "$(grep '^release upload' "$work/asked" | head -2 | grep -o '[^/]*\.\(apk\|json\)' | tr '\n' ' ')" = "huo-0.1.9.apk latest.json " ]

sum=$(sha256sum "$work/release/huo-0.1.101.apk" | cut -d' ' -f1)
jq -e --arg sum "$sum" '.version == "0.1.101" and .code == 101 and .apk == "huo-0.1.101.apk" and .sha256 == $sum and .size == 8 and (.notes | length > 0)' "$work/release/latest.json" > /dev/null
if bash "$here/../publish.sh" "$work/some.apk" 'x y' > /dev/null; then echo "it took a number that is not one"; exit 1; fi
rm -r "$work"
echo "publish.sh: OK"
