#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

VARIANT="${1:-thin}"
case "$VARIANT" in
  thin|full) ;;
  *) echo "usage: $0 thin|full" >&2; exit 2 ;;
esac

NAME="momo-uta-$VARIANT"
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -n 1)
./native/momo-audio/build.sh
MOMO_VARIANT="$VARIANT" .venv/bin/pyinstaller --clean --noconfirm \
  --distpath "dist/$VARIANT" --workpath "build/$VARIANT" \
  packaging/momo_uta.spec

BUILT_APP="dist/$VARIANT/$NAME.app"
APP="dist/$VARIANT/桃歌.app"
rm -rf "$APP"
mv "$BUILT_APP" "$APP"
mkdir -p "$APP/Contents/Helpers"
cp dist/native/momo-audio "$APP/Contents/Helpers/momo-audio"
IDENTITY="${MOMO_CODESIGN_IDENTITY:-}"
ENTITLEMENTS="packaging/entitlements.plist"
HELPER="$APP/Contents/Helpers/momo-audio"
if [ -n "$IDENTITY" ]; then
  codesign --force --options runtime --timestamp --sign "$IDENTITY" "$HELPER"
  codesign --force --deep --options runtime --timestamp \
    --entitlements "$ENTITLEMENTS" --sign "$IDENTITY" "$APP"
else
  # ad-hoc 签名不能携带 restricted entitlement，否则 AMFI 会拒绝启动。
  codesign --force --sign - "$HELPER"
  codesign --force --deep --sign - "$APP"
fi
ZIP="dist/桃歌-${VERSION}-${VARIANT}.zip"
rm -f "$ZIP"
if command -v ditto >/dev/null 2>&1; then
  ditto -c -k --norsrc --noextattr --keepParent "$APP" "$ZIP"
else
  (cd "dist/$VARIANT" && zip -qry "../桃歌-${VERSION}-${VARIANT}.zip" "桃歌.app")
fi
.venv/bin/python scripts/fix_zip_unicode.py "$ZIP"

{
  echo "桃歌 — 打包版本"
  echo "version: ${VERSION:-unknown}"
  echo "commit: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "date: $(date '+%Y-%m-%d %H:%M:%S')"
  echo
  for v in thin full; do
    z="dist/桃歌-${VERSION}-${v}.zip"
    if [ -f "$z" ]; then
      sum=$(shasum -a 256 "$z" | awk '{print $1}')
      echo "$v  $z  sha256=$sum"
    fi
  done
} > dist/VERSIONS.txt
if [ -n "${MOMO_NOTARY_PROFILE:-}" ]; then
  xcrun notarytool submit "$ZIP" --keychain-profile "$MOMO_NOTARY_PROFILE" --wait
  xcrun stapler staple "$APP"
fi
echo "built $APP"
echo "built $ZIP"
