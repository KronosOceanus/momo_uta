#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
NATIVE_OUT="${MOMO_NATIVE_DIST_ROOT:-dist/native}"
mkdir -p "$NATIVE_OUT"
ARCH="${MOMO_SWIFT_ARCH:-$(uname -m)}"
case "$ARCH" in
  amd64|x86_64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "unsupported MOMO_SWIFT_ARCH=$ARCH" >&2; exit 2 ;;
esac
TARGET="${ARCH}-apple-macos12.0"
SWIFT_FLAGS=""
if [ "$ARCH" = "x86_64" ]; then
  SWIFT_FLAGS="-disable-autolinking-runtime-compatibility"
fi
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -n 1)
[ -n "$VERSION" ] || { echo "missing project version" >&2; exit 2; }
printf 'let MOMO_MEDIA_VERSION = "%s"\n' "$VERSION" > "$NATIVE_OUT/momo-media-version.swift"
swiftc -O -target "$TARGET" $SWIFT_FLAGS \
  native/momo-media/main.swift "$NATIVE_OUT/momo-media-version.swift" -o "$NATIVE_OUT/momo-media"
got=$(lipo -archs "$NATIVE_OUT/momo-media" 2>/dev/null || true)
case " $got " in
  *" $ARCH "*) ;;
  *) echo "momo-media architecture [$got], expected $ARCH" >&2; exit 2 ;;
esac
"$NATIVE_OUT/momo-media" --version
echo "built $NATIVE_OUT/momo-media ($ARCH)"
