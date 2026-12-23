#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

VARIANT="${1:-full}"
case "$VARIANT" in
  full) ;;
  *) echo "usage: $0 [full]" >&2; exit 2 ;;
esac

ARCH="${MOMO_TARGET_ARCH:-$(uname -m)}"
case "$ARCH" in
  amd64|x86_64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "unsupported MOMO_TARGET_ARCH=$ARCH (use arm64 or x86_64)" >&2; exit 2 ;;
esac

# PyInstaller invokes lipo from the (possibly Rosetta) build process. The
# arm64 Command Line Tools cannot load libxcrun as x86_64, so build through an
# arm64 lipo wrapper when cross-building on Apple Silicon.
HOST_ARCH=$(uname -m)
if [ "$ARCH" = "x86_64" ] && [ "$HOST_ARCH" = "arm64" ]; then
  PATH="$(pwd)/packaging/rosetta-bin:$PATH"
  export PATH
fi

PACKAGE_FORMAT="${MOMO_PACKAGE_FORMAT:-app}"
case "$PACKAGE_FORMAT" in
  app|zip|dmg|both) ;;
  *) echo "unsupported MOMO_PACKAGE_FORMAT=$PACKAGE_FORMAT (use app, zip, dmg or both)" >&2; exit 2 ;;
esac

PYTHON="${MOMO_PYTHON:-.venv/bin/python}"
PYINSTALLER="${MOMO_PYINSTALLER:-.venv/bin/pyinstaller}"
NAME="momo-uta-$VARIANT"
DIST_ROOT="${MOMO_DIST_ROOT:-dist}"
case "$DIST_ROOT" in
  /*) ;;
  *) DIST_ROOT="$(pwd)/$DIST_ROOT" ;;
esac

require_arch() {
  path=$1
  label=$2
  [ -e "$path" ] || { echo "$label 不存在：$path" >&2; exit 2; }
  got=$(lipo -archs "$path" 2>/dev/null || true)
  case " $got " in
    *" $ARCH "*) ;;
    *) echo "$label 架构为 [$got]，需要 ${ARCH}：$path" >&2; exit 2 ;;
  esac
}
require_script_arch() {
  path=$1
  label=$2
  line=$(head -n 1 "$path" 2>/dev/null || true)
  case "$line" in
    "#!/"*)
      interp=${line#\#!}
      interp=${interp%% *}
      require_arch "$interp" "$label interpreter"
      ;;
    *) require_arch "$path" "$label" ;;
  esac
}
require_arch "$PYTHON" "MOMO_PYTHON"
require_script_arch "$PYINSTALLER" "MOMO_PYINSTALLER"
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -n 1)
OUT="$DIST_ROOT/$ARCH/$VARIANT"
ZIP="$DIST_ROOT/$ARCH/桃歌-${VERSION}-${VARIANT}-${ARCH}.zip"
DMG="$DIST_ROOT/$ARCH/桃歌-${VERSION}-${VARIANT}-${ARCH}.dmg"
mkdir -p "$OUT" "$(dirname "$ZIP")"

MOMO_NATIVE_DIST_ROOT="$DIST_ROOT/native/$ARCH" MOMO_SWIFT_ARCH="$ARCH" ./native/momo-audio/build.sh
MOMO_NATIVE_DIST_ROOT="$DIST_ROOT/native/$ARCH" MOMO_SWIFT_ARCH="$ARCH" ./native/momo-media/build.sh
MOMO_VARIANT="$VARIANT" MOMO_TARGET_ARCH="$ARCH" "$PYINSTALLER" --clean --noconfirm \
  --distpath "$OUT" --workpath "$DIST_ROOT/build/$ARCH/$VARIANT" \
  packaging/momo_uta.spec

BUILT_APP="$OUT/$NAME.app"
APP="$OUT/桃歌.app"
rm -rf "$APP"
mv "$BUILT_APP" "$APP"
# Remove the unused torchaudio FFmpeg integration before signing the app.
"$PYTHON" scripts/strip_torchaudio_ffmpeg.py "$APP"
# COLLECT leaves a raw onedir beside the .app; it is not part of the package.
rm -rf "$OUT/$NAME"
mkdir -p "$APP/Contents/Helpers"
require_arch "$DIST_ROOT/native/$ARCH/momo-audio" "momo-audio candidate helper"
require_arch "$DIST_ROOT/native/$ARCH/momo-media" "momo-media candidate helper"
cp "$DIST_ROOT/native/$ARCH/momo-audio" "$APP/Contents/Helpers/momo-audio"
cp "$DIST_ROOT/native/$ARCH/momo-media" "$APP/Contents/Helpers/momo-media"
IDENTITY="${MOMO_CODESIGN_IDENTITY:-}"
ENTITLEMENTS="packaging/entitlements.plist"
HELPER="$APP/Contents/Helpers/momo-audio"
MEDIA_HELPER="$APP/Contents/Helpers/momo-media"
if [ -n "$IDENTITY" ]; then
  codesign --force --options runtime --timestamp --sign "$IDENTITY" "$HELPER"
  codesign --force --options runtime --timestamp --sign "$IDENTITY" "$MEDIA_HELPER"
  codesign --force --deep --options runtime --timestamp \
    --entitlements "$ENTITLEMENTS" --sign "$IDENTITY" "$APP"
else
  # ad-hoc 签名不能携带 restricted entitlement，否则 AMFI 会拒绝启动。
  codesign --force --sign - "$HELPER"
  codesign --force --sign - "$MEDIA_HELPER"
  codesign --force --deep --sign - "$APP"
fi
if [ "$PACKAGE_FORMAT" = "zip" ] || [ "$PACKAGE_FORMAT" = "both" ]; then
  rm -f "$ZIP"
  if command -v ditto >/dev/null 2>&1; then
    ditto -c -k --norsrc --noextattr --keepParent "$APP" "$ZIP"
  else
    ZIP_ABS="$(pwd)/$ZIP"
    (cd "$OUT" && zip -qry "$ZIP_ABS" "桃歌.app")
  fi
  "$PYTHON" scripts/fix_zip_unicode.py "$ZIP"
fi
if [ "$PACKAGE_FORMAT" = "dmg" ] || [ "$PACKAGE_FORMAT" = "both" ]; then
  ./packaging/dmg.sh "$APP" "$DMG"
fi

if [ "$PACKAGE_FORMAT" = "app" ]; then
  # Local app-only builds do not publish artifact metadata.
  rm -f "$DIST_ROOT/VERSIONS.txt"
else
  {
    echo "桃歌 — 打包版本"
    echo "version: ${VERSION:-unknown}"
    echo "commit: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
    echo "date: $(date '+%Y-%m-%d %H:%M:%S')"
    echo
    for a in arm64 x86_64; do
      for v in full; do
        z="$DIST_ROOT/$a/桃歌-${VERSION}-${v}-${a}.zip"
        if [ -f "$z" ]; then
          sum=$(shasum -a 256 "$z" | awk '{print $1}')
          echo "$a/$v  $z  sha256=$sum"
        fi
        d="$DIST_ROOT/$a/桃歌-${VERSION}-${v}-${a}.dmg"
        if [ -f "$d" ]; then
          sum=$(shasum -a 256 "$d" | awk '{print $1}')
          echo "$a/$v  $d  sha256=$sum"
        fi
      done
    done
  } > "$DIST_ROOT/VERSIONS.txt"
fi
# Keep dist/native/momo-audio: the development app loads it at runtime.
# The signed package contains its own copy under Contents/Helpers.
if [ -n "${MOMO_NOTARY_PROFILE:-}" ]; then
  if [ -f "$DMG" ]; then
    xcrun notarytool submit "$DMG" --keychain-profile "$MOMO_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  elif [ -f "$ZIP" ]; then
    xcrun notarytool submit "$ZIP" --keychain-profile "$MOMO_NOTARY_PROFILE" --wait
    xcrun stapler staple "$APP"
  fi
fi
echo "built $APP"
if [ "$PACKAGE_FORMAT" = "zip" ] || [ "$PACKAGE_FORMAT" = "both" ]; then
  echo "built $ZIP"
fi
if [ "$PACKAGE_FORMAT" = "dmg" ] || [ "$PACKAGE_FORMAT" = "both" ]; then
  echo "built $DMG"
fi
