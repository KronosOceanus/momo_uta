#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
mkdir -p dist/native
# 与 app 的 LSMinimumSystemVersion 保持一致；否则旧 macOS 上 app 能启动但 helper 不能。
ARCH="${MOMO_SWIFT_ARCH:-$(uname -m)}"
TARGET="${ARCH}-apple-macos12.0"
swiftc -O -target "$TARGET" native/momo-audio/main.swift -o dist/native/momo-audio
echo "built dist/native/momo-audio"
