#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

APP="${1:-}"
OUT="${2:-}"
case "$APP" in
  *"/桃歌.app") ;;
  *) echo "usage: $0 <path/to/桃歌.app> <output.dmg>" >&2; exit 2 ;;
esac
[ -d "$APP" ] || { echo "app 不存在：$APP" >&2; exit 2; }
[ -n "$OUT" ] || { echo "缺少 dmg 输出路径" >&2; exit 2; }
mkdir -p "$(dirname "$OUT")"

STAGE=$(mktemp -d "${TMPDIR:-/tmp}/momo-dmg.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT HUP INT TERM
ditto "$APP" "$STAGE/桃歌.app"
ln -s /Applications "$STAGE/Applications"

rm -f "$OUT"
hdiutil create \
  -volname "桃歌" \
  -srcfolder "$STAGE" \
  -ov \
  -format UDZO \
  "$OUT" >/dev/null
echo "built $OUT"
