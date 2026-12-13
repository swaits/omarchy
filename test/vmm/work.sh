#!/bin/bash
set -euo pipefail
start=$EPOCHREALTIME
cp bin/omarchy review.sh
nvim -u NONE -i NONE -n review.sh '+call append(line("$"), "# review complete")' '+wq'
tail -1 review.sh | grep -Fx '# review complete'
head -n -1 review.sh | cmp - bin/omarchy
rg --sort path -n 'systemctl' bin | tee "matches-$1" | tail
test -s "matches-$1"
if [[ $1 != 6 ]]; then cmp matches-6 "matches-$1"; fi
cc -Og -g -DSQLITE_ENABLE_FTS5 sqlite3.c query.c -lm -ldl -o "search-$1"
"./search-$1" <review.sh
awk -v end="$EPOCHREALTIME" -v start="$start" 'BEGIN {print end-start}' >"done-$1"
