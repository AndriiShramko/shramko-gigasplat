#!/usr/bin/env bash
# Put the viewer of the scene comparison (a folder built outside git, about 200 MB) on the hub, beside the
# releases: $GIGA_BASE/releases/shared/scenes/compare, served as /scenes/compare/ (deploy/nginx.conf).
#
#   bash deploy/scenes.sh FOLDER          # FOLDER holds index.html and sizes.json
#
# A file whose name carries its content hash and is already there is not sent again. index.html goes last, so a
# visitor sees either the old viewer or the new one. Files the new viewer does not name are removed afterwards.
# Do not run it for scenes we may not publish.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$HERE/lib.sh"

SRC="${1:?usage: bash deploy/scenes.sh FOLDER}"
[ -f "$SRC/index.html" ] && [ -f "$SRC/sizes.json" ] || die "$SRC is not a built comparison folder (index.html, sizes.json)"

load_hub_env "${GIGA_HUB_ENV:-$HERE/hub.env}"
hub_setup
DST="$BASE/releases/shared/scenes/compare"

have=$(remote "$DST" <<'REMOTE'
mkdir -p "$1" && ls -1 "$1"
echo "avail_kb=$(df -Pk "$1" | awk 'NR==2 {print $4}')"
REMOTE
)
avail=$(printf '%s\n' "$have" | sed -n 's/^avail_kb=//p')
[ "$avail" -ge 2097152 ] || die "REFUSED: less than 2 GB free on the hub ($avail KiB)"

for f in "$SRC"/*; do
  n=$(basename "$f")
  [ "$n" = index.html ] && continue
  if printf '%s\n' "$have" | grep -qxF "$n" && [ "$n" != sizes.json ]; then say "kept $n"; continue; fi
  upload "$f" "$DST/$n"
  remote "$DST/$n" <<'REMOTE'
chmod 644 "$1"
REMOTE
  say "sent $n"
done
upload "$SRC/index.html" "$DST/index.html"
names=$(cd "$SRC" && ls -1)
remote "$DST" "$names" <<'REMOTE'
set -e
cd "$1"
chmod 644 index.html
for f in *; do printf '%s\n' "$2" | grep -qxF "$f" || { rm -f "$f"; echo "removed $f"; }; done
ls -l | tail -n +2 | wc -l
REMOTE
say "DONE: the viewer is in $DST"
