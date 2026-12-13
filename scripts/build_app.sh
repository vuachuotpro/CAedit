#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
EXEC_NAME="CapcutAutoEdit"
APP_NAME="CAedit"
APP_BUNDLE="$ROOT_DIR/dist/${APP_NAME}.app"
RES_DIR="$APP_BUNDLE/Contents/Resources"
ICON_TMP_DIR="$ROOT_DIR/.build/icon_tmp"
PY_FRAMEWORK="/Library/Frameworks/Python.framework/Versions/3.15"

echo "[1/6] Compiling SwiftUI release binary for ${APP_NAME} v2.1.1 (Standalone All-in-One)..."
cd "$ROOT_DIR"
swift build -c release

BIN_PATH="$ROOT_DIR/.build/release/${EXEC_NAME}"
rm -rf "$APP_BUNDLE" "$ICON_TMP_DIR"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$RES_DIR/bin" "$ICON_TMP_DIR/AppIcon.iconset"
cp "$BIN_PATH" "$APP_BUNDLE/Contents/MacOS/${EXEC_NAME}"

echo "[2/6] Generating CAedit macOS AppIcon.icns..."
PY_BIN="$ROOT_DIR/.venv/bin/python3"
if [ ! -x "$PY_BIN" ] && [ -x "/Applications/CAedit.app/Contents/Resources/python_runtime/bin/python3.15" ]; then
  PY_BIN="/Applications/CAedit.app/Contents/Resources/python_runtime/bin/python3.15"
  export PYTHONHOME="/Applications/CAedit.app/Contents/Resources/python_runtime"
  export PYTHONPATH="/Applications/CAedit.app/Contents/Resources/python_site"
  export PYTHONNOUSERSITE=1
  export PYTHONDONTWRITEBYTECODE=1
fi
[ -x "$PY_BIN" ] || PY_BIN="python3"
"$PY_BIN" - <<'PY' "$ICON_TMP_DIR/icon_1024.png"
import sys
from PIL import Image, ImageDraw, ImageFont

out_path = sys.argv[1]
S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
pad = 64
rad = 210
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([pad, pad, S - pad, S - pad], radius=rad, fill=255)

grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
for y in range(S):
    t = y / (S - 1)
    gd.line([(0, y), (S, y)], fill=(int(10 + 10 * t), int(18 + 26 * t), int(38 + 34 * t), 255))
img.paste(grad, (0, 0), mask)

ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
ImageDraw.Draw(ring).rounded_rectangle([pad + 6, pad + 6, S - pad - 6, S - pad - 6], radius=rad - 6, outline=(0, 229, 255, 115), width=10)
img = Image.alpha_composite(img, ring)

d2 = ImageDraw.Draw(img)
bar_y = 740
d2.rounded_rectangle([220, bar_y, 500, bar_y + 34], radius=17, fill=(0, 229, 255, 235))
d2.rounded_rectangle([522, bar_y, 680, bar_y + 34], radius=17, fill=(255, 214, 46, 235))
d2.rounded_rectangle([702, bar_y, 804, bar_y + 34], radius=17, fill=(255, 255, 255, 165))
d2.rounded_rectangle([506, 680, 516, 806], radius=5, fill=(255, 255, 255, 240))

big_font = small_font = None
for fp in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/SFNSRounded.ttf", "/System/Library/Fonts/Helvetica.ttc"):
    try:
        big_font = ImageFont.truetype(fp, 330)
        small_font = ImageFont.truetype(fp, 118)
        break
    except Exception:
        continue
if big_font is None:
    big_font = small_font = ImageFont.load_default()

tb = d2.textbbox((0, 0), "CA", font=big_font)
d2.text(((S - (tb[2] - tb[0])) // 2 - tb[0], 215 - tb[1]), "CA", font=big_font, fill=(255, 255, 255, 255))
sb = d2.textbbox((0, 0), "edit", font=small_font)
d2.text(((S - (sb[2] - sb[0])) // 2 - sb[0], 545 - sb[1]), "edit", font=small_font, fill=(0, 229, 255, 255))
img.save(out_path)
PY

for sz in 16 32 128 256 512; do
  sips -z $sz $sz "$ICON_TMP_DIR/icon_1024.png" --out "$ICON_TMP_DIR/AppIcon.iconset/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  sips -z $sz2 $sz2 "$ICON_TMP_DIR/icon_1024.png" --out "$ICON_TMP_DIR/AppIcon.iconset/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICON_TMP_DIR/AppIcon.iconset" -o "$RES_DIR/AppIcon.icns"

echo "[3/6] Bundling Engine/, Workspace/ (Templates, HyperFrames Library, Style Profiles, LUTs) & Skills..."
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' "$ROOT_DIR/Engine" "$RES_DIR/"
mkdir -p "$RES_DIR/Workspace/Shared_Assets" "$RES_DIR/Skills"
rsync -a --exclude='.DS_Store' "$ROOT_DIR/Workspace/CapCut_Templates" "$RES_DIR/Workspace/"
rsync -a --exclude='.DS_Store' --exclude='.snapshots' "$ROOT_DIR/Workspace/Style_Profiles" "$RES_DIR/Workspace/"
if [ -d "$ROOT_DIR/Workspace/HyperFrames_Library" ]; then
  rsync -a --exclude='.DS_Store' "$ROOT_DIR/Workspace/HyperFrames_Library" "$RES_DIR/Workspace/"
fi
if [ -d "$ROOT_DIR/.agents/skills/caedit-director" ]; then
  rsync -a --exclude='.DS_Store' "$ROOT_DIR/.agents/skills/caedit-director" "$RES_DIR/Skills/"
fi
if [ -d "$ROOT_DIR/Workspace/Tools/hyperframes" ]; then
  mkdir -p "$RES_DIR/Workspace/Tools/hyperframes"
  [ -f "$ROOT_DIR/Workspace/Tools/hyperframes/package.json" ] && cp "$ROOT_DIR/Workspace/Tools/hyperframes/package.json" "$RES_DIR/Workspace/Tools/hyperframes/"
  [ -f "$ROOT_DIR/Workspace/Tools/hyperframes/package-lock.json" ] && cp "$ROOT_DIR/Workspace/Tools/hyperframes/package-lock.json" "$RES_DIR/Workspace/Tools/hyperframes/"
fi
if [ -f "$ROOT_DIR/Workspace/Tools/hyperframes/node_modules/gsap/dist/gsap.min.js" ]; then
  mkdir -p "$RES_DIR/Workspace/Tools/hyperframes/node_modules/gsap/dist"
  cp "$ROOT_DIR/Workspace/Tools/hyperframes/node_modules/gsap/dist/gsap.min.js" "$RES_DIR/Workspace/Tools/hyperframes/node_modules/gsap/dist/"
fi
[ -d "$ROOT_DIR/Workspace/Shared_Assets/LUTS" ] && rsync -a --exclude='.DS_Store' "$ROOT_DIR/Workspace/Shared_Assets/LUTS" "$RES_DIR/Workspace/Shared_Assets/"
[ -d "$ROOT_DIR/Workspace/Shared_Assets/BGM" ] && rsync -a --exclude='.DS_Store' "$ROOT_DIR/Workspace/Shared_Assets/BGM" "$RES_DIR/Workspace/Shared_Assets/"
cp "$ROOT_DIR/Workspace/Shared_Assets/capcut_catalog.json" "$RES_DIR/Workspace/Shared_Assets/"
cp "$ROOT_DIR/Workspace/Shared_Assets/capcut_sfx_library.json" "$RES_DIR/Workspace/Shared_Assets/"

echo "[4/6] Bundling Relocated Portable arm64 Python 3.15 + MLX site-packages..."
PY_DST="$RES_DIR/python_runtime"
mkdir -p "$PY_DST/bin" "$PY_DST/lib"
# Thin REAL Python binary (not launcher stub) & lib to arm64 only (saves ~50% size!) and make 100% relocatable
lipo -thin arm64 "$PY_FRAMEWORK/Resources/Python.app/Contents/MacOS/Python" -output "$PY_DST/bin/python3.15"
lipo -thin arm64 "$PY_FRAMEWORK/Python" -output "$PY_DST/Python"
chmod +x "$PY_DST/bin/python3.15" "$PY_DST/Python"
ln -sf python3.15 "$PY_DST/bin/python3"
install_name_tool -id "@executable_path/../Python" "$PY_DST/Python"
install_name_tool -change "$PY_FRAMEWORK/Python" "@executable_path/../Python" "$PY_DST/bin/python3.15"

# Copy stdlib (excluding tests/idle/tkinter/docs/pycache) + relocate any .so referencing Python.framework
rsync -a \
  --exclude='__pycache__' --exclude='*.pyc' --exclude='test' --exclude='tests' \
  --exclude='idlelib' --exclude='tkinter' --exclude='turtledemo' --exclude='ensurepip' \
  --exclude='site-packages' --exclude='config-*' \
  "$PY_FRAMEWORK/lib/python3.15" "$PY_DST/lib/"
# Also copy bundled OpenSSL/etc dylibs inside Python.framework/lib if present
for dylib in "$PY_FRAMEWORK/lib"/*.dylib; do
  [ -f "$dylib" ] && cp -L "$dylib" "$PY_DST/lib/" || true
done
# Relocate lib-dynload .so modules referencing $PY_FRAMEWORK
find "$PY_DST/lib" -name "*.so" -o -name "*.dylib" | while read -r mod; do
  if otool -L "$mod" 2>/dev/null | grep -q "$PY_FRAMEWORK"; then
    chmod u+w "$mod" 2>/dev/null || true
    install_name_tool -change "$PY_FRAMEWORK/Python" "@executable_path/../Python" "$mod" 2>/dev/null || true
    for dl in "$PY_DST/lib"/*.dylib; do
      [ -f "$dl" ] || continue
      bn="$(basename "$dl")"
      install_name_tool -change "$PY_FRAMEWORK/lib/$bn" "@executable_path/../lib/$bn" "$mod" 2>/dev/null || true
    done
  fi
done

# Copy verified MLX/Qwen/Whisper/Pillow site-packages (prefer .venv, fallback to installed /Applications/CAedit.app!)
if [ -d "$ROOT_DIR/.venv/lib/python3.15/site-packages" ]; then
  SITE_SRC="$ROOT_DIR/.venv/lib/python3.15/site-packages/"
elif [ -d "/Applications/CAedit.app/Contents/Resources/python_site" ]; then
  SITE_SRC="/Applications/CAedit.app/Contents/Resources/python_site/"
else
  echo "[ERROR] Cannot find python site-packages (.venv or /Applications/CAedit.app)." >&2
  exit 1
fi
rsync -a --exclude='__pycache__' --exclude='*.pyc' --exclude='.DS_Store' "$SITE_SRC" "$RES_DIR/python_site/"

echo "[5/6] Bundling static macOS arm64 ffmpeg & ffprobe..."
if [ -x "/Applications/CAedit.app/Contents/Resources/bin/ffmpeg" ] && [ -x "/Applications/CAedit.app/Contents/Resources/bin/ffprobe" ]; then
  cp "/Applications/CAedit.app/Contents/Resources/bin/ffmpeg" "$RES_DIR/bin/ffmpeg"
  cp "/Applications/CAedit.app/Contents/Resources/bin/ffprobe" "$RES_DIR/bin/ffprobe"
  chmod +x "$RES_DIR/bin/ffmpeg" "$RES_DIR/bin/ffprobe"
  echo "  [OK] Reused verified static arm64 ffmpeg & ffprobe!"
else
  FF_TMP="$ICON_TMP_DIR/ff"
  mkdir -p "$FF_TMP"
  if curl -fsSL --connect-timeout 15 "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffmpeg.zip" -o "$FF_TMP/ffmpeg.zip" && \
     curl -fsSL --connect-timeout 15 "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/ffprobe.zip" -o "$FF_TMP/ffprobe.zip"; then
    unzip -qo "$FF_TMP/ffmpeg.zip" -d "$FF_TMP/ff_out"
    unzip -qo "$FF_TMP/ffprobe.zip" -d "$FF_TMP/fp_out"
    cp "$FF_TMP/ff_out/ffmpeg" "$RES_DIR/bin/ffmpeg"
    cp "$FF_TMP/fp_out/ffprobe" "$RES_DIR/bin/ffprobe"
    chmod +x "$RES_DIR/bin/ffmpeg" "$RES_DIR/bin/ffprobe"
    echo "  [OK] Bundled static arm64 ffmpeg & ffprobe!"
  else
    echo "  [WARN] Could not download static ffmpeg; app will fall back to system/Homebrew ffmpeg."
  fi
fi

echo "[6/6] Writing Info.plist & signing standalone ${APP_NAME}.app..."
cat > "$APP_BUNDLE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleExecutable</key>
    <string>${EXEC_NAME}</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.eros.caedit</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.1.1</string>
    <key>CFBundleVersion</key>
    <string>4</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>NSHumanReadableCopyright</key>
    <string>Copyright © 2026 ReviewOS</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
EOF

# Strip any accidental __pycache__ / .pyc / .DS_Store BEFORE signing so macOS sealed resources stay 100% valid
find "$APP_BUNDLE" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
find "$APP_BUNDLE" -name "*.pyc" -o -name ".DS_Store" -delete 2>/dev/null || true

# Explicitly sign relocated binaries & dylibs (macOS arm64 requires valid signatures after install_name_tool)
codesign --force --sign - "$PY_DST/Python" "$PY_DST/bin/python3.15" >/dev/null 2>&1 || true
[ -x "$RES_DIR/bin/ffmpeg" ] && codesign --force --sign - "$RES_DIR/bin/ffmpeg" "$RES_DIR/bin/ffprobe" >/dev/null 2>&1 || true
[ -x "$RES_DIR/Engine/bin/vision_ane" ] && codesign --force --sign - "$RES_DIR/Engine/bin/vision_ane" >/dev/null 2>&1 || true
find "$PY_DST/lib" -type f \( -name "*.so" -o -name "*.dylib" \) -exec codesign --force --sign - {} + >/dev/null 2>&1 || true
find "$RES_DIR/python_site" -type f \( -name "*.so" -o -name "*.dylib" \) -exec codesign --force --sign - {} + >/dev/null 2>&1 || true
codesign --force --sign - "$APP_BUNDLE"
codesign --verify --strict "$APP_BUNDLE"
rm -rf "$ICON_TMP_DIR"
echo "[OK] Packaged & Signature-Verified Standalone All-in-One ${APP_NAME} v2.1.1 -> $APP_BUNDLE ($(du -sh "$APP_BUNDLE" | awk '{print $1}'))"
