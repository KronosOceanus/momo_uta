#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p dist/native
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
swiftc -O -target "$TARGET" $SWIFT_FLAGS native/momo-audio/main.swift -o dist/native/momo-audio
got=$(lipo -archs dist/native/momo-audio 2>/dev/null || true)
case " $got " in
  *" $ARCH "*) ;;
  *) echo "helper 架构为 [$got]，需要 $ARCH" >&2; exit 2 ;;
esac
echo "built dist/native/momo-audio ($ARCH)"
