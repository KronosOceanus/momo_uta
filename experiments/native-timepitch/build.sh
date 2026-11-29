#!/bin/sh
set -eu
cd "$(dirname "$0")"
ARCH="${MOMO_SWIFT_ARCH:-$(uname -m)}"
swiftc -O -target "${ARCH}-apple-macos12.0" render.swift -o render
echo "built $(pwd)/render"
