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

# A mounted volume with the same name can make hdiutil report "Resource busy".
# Use a per-artifact volume name and retry transient busy failures.
VOLUME="桃歌-$(basename "$OUT" .dmg)"
attempt=1
while :; do
  rm -f "$OUT"
  if hdiutil create \
      -volname "$VOLUME" \
      -srcfolder "$STAGE" \
      -ov \
      -format UDZO \
      "$OUT" >/dev/null; then
    break
  else
    status=$?
  fi
  if [ "$attempt" -ge 3 ]; then
    echo "hdiutil create failed after ${attempt} attempts (status ${status})" >&2
    exit "$status"
  fi
  attempt=$((attempt + 1))
  sleep 2
done
echo "built $OUT"
