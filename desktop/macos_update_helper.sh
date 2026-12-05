#!/bin/bash
# Runs only after the signed-manifest verifier has authenticated ready.dmg.
# The installed app is replaced only after the candidate passes bundle checks
# and the frozen editor/PDF smoke test. No teacher data lives in the app bundle.
set -euo pipefail

APP_NAME='答题卡生成器.app'
root="${1:?app}" cache="${2:?cache}" parent_pid="${3:?pid}" version="${4:?version}" expected_hash="${5:?sha256}"
case "$root" in
  "/Applications/$APP_NAME"|"$HOME/Applications/$APP_NAME") ;;
  *) exit 2 ;;
esac
[[ "$parent_pid" =~ ^[0-9]+$ && "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$expected_hash" =~ ^[0-9a-f]{64}$ ]] || exit 2
[[ -d "$root" && ! -L "$root" && ! -L "$(dirname "$root")" ]] || exit 2
parent="$(dirname "$root")"
[[ -w "$parent" && -d "$cache" && ! -L "$cache" ]] || exit 2
dmg="$cache/ready.dmg"
log="$cache/macos-update.log"
exec >>"$log" 2>&1
echo "$(date) update to $version started"

mount='' stage='' backup='' validation='' old_moved=0 new_moved=0
cleanup() {
  status=$?
  if [[ "$status" -ne 0 && "$old_moved" -eq 1 && "$new_moved" -eq 0 && -d "$backup/$APP_NAME" ]]; then
    mv "$backup/$APP_NAME" "$root" || true
  fi
  [[ -z "$mount" ]] || hdiutil detach "$mount" -quiet || true
  [[ -z "$mount" ]] || rmdir "$mount" || true
  [[ -z "$stage" ]] || rm -rf "$stage"
  [[ -z "$validation" ]] || rm -rf "$validation"
  if [[ -n "$backup" ]]; then
    if [[ "$status" -eq 0 || "$old_moved" -eq 0 ]]; then rm -rf "$backup"; fi
  fi
  echo "$(date) update finished with status $status"
}
trap cleanup EXIT

for _ in $(seq 1 120); do
  if ! kill -0 "$parent_pid" 2>/dev/null; then break; fi
  sleep 1
done
if kill -0 "$parent_pid" 2>/dev/null; then
  echo 'Editor did not exit; existing app retained'
  exit 1
fi

[[ -f "$dmg" && ! -L "$dmg" ]] || exit 1
actual_hash="$(shasum -a 256 "$dmg")"
[[ "${actual_hash%% *}" == "$expected_hash" ]] || { echo 'DMG hash mismatch'; exit 1; }
hdiutil verify "$dmg"
mount="$(mktemp -d "$cache/mount.XXXXXX")"
hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$dmg"
candidate="$mount/$APP_NAME"
[[ -d "$candidate" && ! -L "$candidate" ]] || exit 1
info="$candidate/Contents/Info.plist"
bundle_id="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$info")"
bundle_version="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$info")"
[[ "$bundle_id" == 'com.papercraft.answercard' && "$bundle_version" == "$version" ]] || { echo 'Wrong bundle identity or version'; exit 1; }
codesign --verify --deep --strict "$candidate"
lipo -verify_arch arm64 "$candidate/Contents/MacOS/答题卡生成器"

stage="$(mktemp -d "$parent/.papercraft-stage.XXXXXX")"
ditto "$candidate" "$stage/$APP_NAME"
codesign --verify --deep --strict "$stage/$APP_NAME"
validation="$(mktemp -d "$cache/validation.XXXXXX")"
"$stage/$APP_NAME/Contents/MacOS/答题卡生成器" --smoke-test "$validation"

backup="$(mktemp -d "$parent/.papercraft-backup.XXXXXX")"
mv "$root" "$backup/$APP_NAME"
old_moved=1
mv "$stage/$APP_NAME" "$root"
new_moved=1
if ! open "$root"; then
  mv "$root" "$stage/$APP_NAME"
  mv "$backup/$APP_NAME" "$root"
  old_moved=0
  new_moved=0
  echo 'Reopen failed; previous app restored'
  exit 1
fi
rm -rf "$backup"
backup=''
echo 'Update installed and reopened'
