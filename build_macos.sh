#!/bin/bash
# Build the shared-editor macOS application for the current Apple Silicon Mac.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-$ROOT/.venv-macos/bin/python}"
SKIP_TESTS=0
SKIP_SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --skip-tests) SKIP_TESTS=1 ;;
    --skip-smoke-test) SKIP_SMOKE=1 ;;
    *) echo "未知参数：$arg" >&2; exit 2 ;;
  esac
done

if [[ ! -x "$PYTHON" ]]; then
  echo "找不到 Python 3.11：$PYTHON" >&2
  echo "请先运行：/opt/homebrew/bin/python3.11 -m venv .venv-macos && .venv-macos/bin/python -m pip install -r requirements-macos.txt" >&2
  exit 1
fi

"$PYTHON" - <<'PY'
import platform,sys
if sys.version_info[:2] != (3,11):
    raise SystemExit('macOS 构建必须使用 Python 3.11')
if platform.machine() != 'arm64':
    raise SystemExit('当前脚本为本机 Apple Silicon 构建，Python 必须是 arm64')
import PyInstaller,fitz,dmgbuild
from PySide6 import QtWebEngineWidgets
print('构建环境：Python',sys.version.split()[0],platform.machine())
PY

if [[ "$SKIP_TESTS" == 0 ]]; then
  "$PYTHON" -m pytest
  node --test tests/*.test.mjs
fi

"$PYTHON" -m tools.version_metadata
"$PYTHON" -m PyInstaller \
  --noconfirm --clean --windowed --onedir \
  --name "答题卡生成器" \
  --target-arch arm64 \
  --osx-bundle-identifier com.papercraft.answercard \
  --icon "$ROOT/app/resources/app_icon.png" \
  --workpath "$ROOT/build/macos-pyinstaller" \
  --specpath "$ROOT/build" \
  --distpath "$ROOT/dist" \
  --collect-all pymupdf \
  --copy-metadata PySide6 \
  --copy-metadata PyMuPDF \
  --hidden-import PySide6.QtWebEngineCore \
  --hidden-import PySide6.QtWebEngineWidgets \
  --add-data "$ROOT/app/resources:app/resources" \
  --add-data "$ROOT/desktop/macos_update_helper.sh:desktop" \
  --add-data "$ROOT/web/static:web/static" \
  --add-data "$ROOT/reference_workbench/desktop:reference_workbench/desktop" \
  "$ROOT/run_desktop.py"

APP="$ROOT/dist/答题卡生成器.app"
EXECUTABLE="$APP/Contents/MacOS/答题卡生成器"
[[ -x "$EXECUTABLE" ]] || { echo "未生成可执行的 .app" >&2; exit 1; }
"$PYTHON" - "$APP/Contents/Info.plist" <<'PY'
import plistlib,sys
from pathlib import Path
from app import APP_VERSION
path=Path(sys.argv[1]);info=plistlib.loads(path.read_bytes())
info['CFBundleShortVersionString']=APP_VERSION
info['CFBundleVersion']=APP_VERSION
path.write_bytes(plistlib.dumps(info))
PY
# PyInstaller uses ad-hoc signing for arm64; changing Info.plist requires a
# final ad-hoc re-sign of the complete bundle. This is NOT Developer ID signing.
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"
[[ -f "$APP/Contents/Frameworks/desktop/macos_update_helper.sh" ]] || { echo "缺少 macOS 更新助手" >&2; exit 1; }
find "$APP" -name QtWebEngineProcess -type f -perm -111 | grep -q . || { echo "缺少 QtWebEngineProcess" >&2; exit 1; }
find "$APP" -path '*app/resources/fonts/DroidSansFallbackFull.ttf' -type f | grep -q . || { echo "缺少内置字体" >&2; exit 1; }
find "$APP" -path '*app/resources/translations/qtbase_zh_CN.qm' -type f | grep -q . || { echo "缺少 Qt 中文翻译" >&2; exit 1; }
find "$APP" -path '*web/static/index.html' -type f | grep -q . || { echo "缺少网页编辑器静态资源" >&2; exit 1; }

if [[ "$SKIP_SMOKE" == 0 ]]; then
  SMOKE_DIR="$(mktemp -d "$ROOT/build/macos-frozen-smoke-XXXXXX")"
  # Qt WebEngine on macOS requires the native Cocoa compositor; forcing the
  # offscreen QPA plugin can segfault even though the packaged app is valid.
  "$EXECUTABLE" --smoke-test "$SMOKE_DIR"
  "$PYTHON" - "$SMOKE_DIR/results.json" <<'PY'
import json,sys
data=json.load(open(sys.argv[1],encoding='utf-8'))
if not data.get('ok'):
    raise SystemExit(data.get('error') or '打包版 smoke test 失败')
print('打包版 smoke test：',len(data.get('checks',[])),'项通过')
PY
fi

DMG="$ROOT/dist/答题卡生成器-macOS-arm64.dmg"
DMG_TEMP="$ROOT/dist/.答题卡生成器-macOS-arm64-building.dmg"
cleanup_dmg() {
  rm -f "$DMG_TEMP"
}
trap cleanup_dmg EXIT
"$PYTHON" -m tools.create_macos_dmg "$APP" "$DMG_TEMP"
hdiutil verify "$DMG_TEMP"
mv -f "$DMG_TEMP" "$DMG"
echo "构建完成：$APP"
echo "下载包：$DMG"
echo "未使用 Apple Developer ID 证书，未公证；Apple Silicon 二进制仅含 PyInstaller 所需的 ad-hoc 签名。"

VERSION="$($PYTHON -c 'from app import APP_VERSION;print(APP_VERSION)')"
VERSIONED="$ROOT/dist/answer-card-${VERSION}-macos-arm64.dmg"
cp "$DMG" "$VERSIONED"
"$PYTHON" -m tools.manage_installers "$VERSIONED"
