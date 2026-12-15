#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.0.0}"
VERSION="${VERSION#v}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_BUNDLE="$ROOT_DIR/dist/CAedit Pro.app"
DMG_PATH="$ROOT_DIR/dist/CAedit-Pro-v${VERSION}-macOS-arm64.dmg"

if [ ! -d "$APP_BUNDLE" ]; then
  echo "[ERROR] Missing $APP_BUNDLE. Build CAedit Pro.app first." >&2
  exit 1
fi

TMP_DMG_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DMG_DIR"' EXIT

cp -R "$APP_BUNDLE" "$TMP_DMG_DIR/CAedit Pro.app"
ln -s /Applications "$TMP_DMG_DIR/Applications"

cat > "$TMP_DMG_DIR/HUONG_DAN_CAI_DAT - INSTALL_GUIDE.txt" <<EOF
================================================================================
CAedit Pro v${VERSION}: AI Large-Archive Auto-Editor for CapCut Desktop (macOS)
Publisher: ReviewOS | Side-by-side compatible with CAedit v2.1
================================================================================

[TIENG VIET] HUONG DAN CAI DAT NHANH
--------------------------------------------------------------------------------
1. Keo tha "CAedit Pro.app" vao thu muc Applications ben canh (chay song song
   hoan toan voi CAedit.app v2.1, khong ghi de!).
2. Neu macOS bao "CAedit Pro is damaged and can't be opened":
   Mo Terminal va dan dung lenh sau roi bam Enter:

   xattr -cr "/Applications/CAedit Pro.app"

3. Mo CAedit Pro tu Applications:
   - Du lieu dung chung (Models, Theme Packs, LUTs, Skills) nam tai:
     ~/Documents/CAedit_Data (dung chung model voi CAedit v2.1, khong tai lai).

[ENGLISH] QUICK INSTALL GUIDE
--------------------------------------------------------------------------------
1. Drag and drop "CAedit Pro.app" into Applications (installs side-by-side with
   CAedit.app v2.1 without overwriting it).
2. If macOS shows a Gatekeeper warning:
   Open Terminal and run:

   xattr -cr "/Applications/CAedit Pro.app"
================================================================================
EOF

rm -f "$DMG_PATH"
hdiutil create -volname "CAedit Pro v${VERSION}" -srcfolder "$TMP_DMG_DIR" -ov -format UDZO "$DMG_PATH"
echo "[OK] Built macOS DMG with Install Guide -> $DMG_PATH ($(du -sh "$DMG_PATH" | awk '{print $1}'))"
