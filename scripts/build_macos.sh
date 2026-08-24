#!/usr/bin/env bash
# ache-manager macOS 打包脚本（需在 macOS 上运行）
# 产物：dist/Ache Manager.app 与 dist/AcheManager-<版本>-macos.dmg
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION="1.3.0"
APP_NAME="Ache Manager"
ICNS="app/assets/icon.icns"

# ---------- 1. 依赖 ----------
if command -v uv >/dev/null 2>&1; then
    RUN="uv run"
    uv sync 2>/dev/null || uv pip install PySide6 pyinstaller
else
    RUN="python3"
    python3 -m pip install --quiet PySide6 pyinstaller
fi

# ---------- 2. 生成 .icns 应用图标（从 icon.ico 转换，已有则跳过） ----------
if [ ! -f "$ICNS" ]; then
    echo ">> 生成 macOS 图标 $ICNS"
    TMP_ICON=$(mktemp -d)
    sips -s format png app/assets/icon.ico --out "$TMP_ICON/icon.png" >/dev/null
    mkdir "$TMP_ICON/icon.iconset"
    for size in 16 32 128 256 512; do
        sips -z "$size" "$size" "$TMP_ICON/icon.png" \
            --out "$TMP_ICON/icon.iconset/icon_${size}x${size}.png" >/dev/null
        double=$((size * 2))
        sips -z "$double" "$double" "$TMP_ICON/icon.png" \
            --out "$TMP_ICON/icon.iconset/icon_${size}x${size}@2x.png" >/dev/null
    done
    iconutil -c icns "$TMP_ICON/icon.iconset" -o "$ICNS"
    rm -rf "$TMP_ICON"
fi

# ---------- 3. PyInstaller 打包为 .app ----------
echo ">> PyInstaller 打包"
$RUN pyinstaller --noconfirm --windowed \
    --name "$APP_NAME" \
    --icon "$ICNS" \
    --add-data "app/ui/styles.qss:app/ui" \
    --add-data "app/ui/styles_dark.qss:app/ui" \
    --add-data "app/assets/icon.ico:app/assets" \
    --add-data "$ICNS:app/assets" \
    main.py

# ---------- 4. 生成 .dmg 安装包（含 Applications 快捷方式） ----------
echo ">> 生成 DMG"
DMG_TMP=$(mktemp -d)
cp -R "dist/$APP_NAME.app" "$DMG_TMP/"
ln -s /Applications "$DMG_TMP/Applications"
hdiutil create \
    -volname "$APP_NAME" \
    -srcfolder "$DMG_TMP" \
    -ov -format UDZO \
    "dist/AcheManager-${VERSION}-macos.dmg" >/dev/null
rm -rf "$DMG_TMP"

echo ">> 完成："
echo "   dist/$APP_NAME.app"
echo "   dist/AcheManager-${VERSION}-macos.dmg"
