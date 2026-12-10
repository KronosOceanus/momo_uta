#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p "${MOMO_NATIVE_DIST_ROOT:-dist/native}"
NATIVE_OUT="${MOMO_NATIVE_DIST_ROOT:-dist/native}/momo-audio"
# 与 app 的 LSMinimumSystemVersion 保持一致；否则旧 macOS 上 app 能启动但 helper 不能。
ARCH="${MOMO_SWIFT_ARCH:-$(uname -m)}"
case "$ARCH" in
  amd64|x86_64) ARCH=x86_64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "unsupported MOMO_SWIFT_ARCH=$ARCH" >&2; exit 2 ;;
esac
TARGET="${ARCH}-apple-macos12.0"
# The arm64 Command Line Tools ship no x86_64 Swift compatibility slice.
# macOS 12 provides the runtime; skip the unavailable x86 compatibility archive.
SWIFT_FLAGS=""
if [ "$ARCH" = "x86_64" ]; then
  SWIFT_FLAGS="-disable-autolinking-runtime-compatibility"
fi
swiftc -O -target "$TARGET" $SWIFT_FLAGS native/momo-audio/main.swift -o "$NATIVE_OUT"
got=$(lipo -archs "$NATIVE_OUT" 2>/dev/null || true)
case " $got " in
  *" $ARCH "*) ;;
  *) echo "helper 架构为 [$got]，需要 $ARCH" >&2; exit 2 ;;
esac
echo "built $NATIVE_OUT ($ARCH)"
