#!/usr/bin/env bash
# Puts an apk in the release `android`, the fixed one that the app looks at. Only the release job of android.yml runs it.
# The apk goes first and latest.json last, so nobody is ever told of a file that is not there yet.
# Usage: publish.sh <apk> <number of the run>     with GH_TOKEN and GITHUB_REPOSITORY in the environment
set -euo pipefail

apk=$1
run=$2
tag=android
[[ $run =~ ^[0-9]+$ ]] || { echo "not the number of a run: $run"; exit 1; }
work=$(mktemp -d)
name=huo-0.1.$run.apk
export GH_REPO=$GITHUB_REPOSITORY

if ! gh release view $tag > /dev/null 2>&1; then
  gh release create $tag --latest=false --target "${GITHUB_SHA:-main}" --title "Huo for Android" \
    --notes "The Android app of Huo. The first time, download the apk here and open it on the phone; after that the app finds the new ones by itself. How it is made: apps/android/README.md"
fi

# A run started again from days ago must not take the place of a newer one.
out=0
if gh release download $tag --pattern latest.json --dir "$work/old" 2> /dev/null; then out=$(jq -r '.code // 0' "$work/old/latest.json"); fi
if [ "$out" -gt "$run" ]; then echo "::notice::version 0.1.$out is out already: nothing to do"; exit 0; fi

# What the notice says is new: the title of the pull request, or of the commit when it did not come by one.
new=$(git log -1 --format=%s)
case $new in "Merge pull request"*) new=$(git log -1 --format=%b | awk 'NF && !done { print; done = 1 }') ;; esac

cp "$apk" "$work/$name"
jq -n --arg version "0.1.$run" --argjson code "$run" --arg apk "$name" --arg sha256 "$(sha256sum "$work/$name" | cut -d' ' -f1)" \
  --argjson size "$(stat -c %s "$work/$name")" --arg notes "$new" '$ARGS.named' > "$work/latest.json"
cat "$work/latest.json"

gh release upload $tag "$work/$name" --clobber
gh release upload $tag "$work/latest.json" --clobber

# This one and the one before stay; the one before is for whoever was downloading it.
gh release view $tag --json assets --jq '.assets[].name' | { grep -E '^huo-0\.1\.[0-9]+\.apk$' || true; } | sort -t. -k3,3nr | tail -n +3 |
  while read -r old; do gh release delete-asset $tag "$old" --yes; done
echo "::notice::Huo for Android 0.1.$run is out"
