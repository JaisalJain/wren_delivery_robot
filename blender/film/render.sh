#!/bin/bash
# Renders the whole film in jobs of under ten minutes, one after another, and goes on where it stopped.
#
#   blender/film/render.sh --recording FILE [more options of film.py]
#
# MINUTES changes how long one job may take.
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; root="$(cd "$here/../.." && pwd)"
[ $# -gt 0 ] || { sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
mkdir -p "$root/generated/film"
log="$root/generated/film/render.log"
failed=0
while true; do
  "$root/tools/render" "$here/film.py" "$@" --minutes "${MINUTES:-9}" > "$log.now" 2>&1; result=$?
  grep -E "^(ready|[0-9]_[0-9]+\.png|time is up|render:)" "$log.now" | tee -a "$log"
  if [ $result -ne 0 ]; then
    failed=$((failed + 1)); echo "a job stopped with $result; see $log.now"
    [ $failed -ge 3 ] && exit 1
    sleep 20; continue
  fi
  failed=0
  grep -q "^time is up" "$log.now" || break
done
echo "the film's pictures are complete" | tee -a "$log"
