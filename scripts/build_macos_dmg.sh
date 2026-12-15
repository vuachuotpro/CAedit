#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-2.1.1}"
VERSION="${VERSION#v}"
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_BUNDLE="$ROOT_DIR/dist/CAedit.app"
DMG_PATH="$ROOT_DIR/dist/CAedit-v${VERSION}-macOS-arm64.dmg"

if [ ! -d "$APP_BUNDLE" ]; then
  echo "[ERROR] Missing $APP_BUNDLE. Build CAedit.app first." >&2
  exit 1
fi

TMP_DMG_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DMG_DIR"' EXIT

cp -R "$APP_BUNDLE" "$TMP_DMG_DIR/CAedit.app"
ln -s /Applications "$TMP_DMG_DIR/Applications"

cat > "$TMP_DMG_DIR/HUONG_DAN_CAI_DAT - INSTALL_GUIDE.txt" <<EOF
================================================================================
CAedit v${VERSION}: AI Auto-Editor for CapCut Desktop (macOS Apple Silicon)
Publisher: ReviewOS | https://github.com/vuachuotpro/CAedit
================================================================================

[TIENG VIET] HUONG DAN CAI DAT NHANH
--------------------------------------------------------------------------------
1. Keo tha CAedit.app vao thu muc Applications ben canh.
2. Neu macOS bao "CAedit is damaged and can't be opened" (Gatekeeper chan app
   chua ky Apple Developer ID):
   Mo Terminal va dan dung lenh sau roi bam Enter:

   xattr -cr /Applications/CAedit.app

3. Mo CAedit tu Applications:
   - App da tich hop san Python AI, MLX, FFmpeg va toan bo bo chu de.
   - Du lieu dung chung (Models, Theme Packs, LUTs, Skills) nam tai:
     ~/Documents/CAedit_Data
   - Lan chay dau tien app se tu dong tai model AI (Qwen3-ASR & Qwen3.5-9B)
     ve ~/Documents/CAedit_Data/Models.nosync (chay offline hoan toan ve sau).

[ENGLISH] QUICK INSTALL GUIDE
--------------------------------------------------------------------------------
1. Drag and drop CAedit.app into the Applications folder.
2. If macOS shows "CAedit is damaged and can't be opened" (Gatekeeper warning
   for open-source ad-hoc signed builds):
   Open Terminal and run:

   xattr -cr /Applications/CAedit.app

3. Launch CAedit from Applications:
   - All-in-One bundle includes Python AI runtime, MLX, FFmpeg, and Theme Packs.
   - Shared editable data (Models, Theme Packs, LUTs, Skills) lives in:
     ~/Documents/CAedit_Data
   - First analysis automatically downloads local AI models once, then runs
     100% offline.
================================================================================
EOF

rm -f "$DMG_PATH"
hdiutil create -volname "CAedit v${VERSION}" -srcfolder "$TMP_DMG_DIR" -ov -format UDZO "$DMG_PATH"
echo "[OK] Built macOS DMG with Install Guide -> $DMG_PATH ($(du -sh "$DMG_PATH" | awk '{print $1}'))"
