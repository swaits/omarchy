#!/bin/bash

set -euo pipefail
source "$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/base-test.sh"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export OMARCHY_MEMINFO="$tmp/meminfo" OMARCHY_SYSCTL_DIR="$tmp/sysctl.d"
conf="$OMARCHY_SYSCTL_DIR/90-omarchy-writeback.conf"
findmnt() { echo '/dev/mapper/root[/@]'; }
lsblk() {
  [[ ${!#} == /dev/mapper/root ]] || return 1
  printf '%s\n' 'crypt 0 root' "$storage"
}
export -f findmnt lsblk
check_limits() {
  local -x storage=$2
  printf 'MemTotal: %s kB\n' "$1" >"$OMARCHY_MEMINFO"
  "$ROOT/bin/omarchy-apply-writeback"
  diff -u <(printf 'vm.dirty_background_bytes=%d\nvm.dirty_bytes=%d\n' \
    "$(( $3 * 1048576 ))" "$(( $4 * 1048576 ))") "$conf" || fail "limits for $1 KiB on $2"
}

check_limits 524288 'disk 0 nvme0n1' 16 64
check_limits 2097152 'disk 1 sda' 32 128
check_limits 6291456 'disk 0 sda' 96 384
check_limits 8388607 'disk 0 nvme0n1' 127 511
check_limits 67108864 'disk 0 nvme0n1' 128 512
check_limits 67108864 'disk 0 mmcblk0' 64 256
check_limits 67108864 $'disk 0 sda\ndisk 1 sdb' 64 256
check_limits 67108864 '' 64 256
pass "writeback limits follow RAM and the underlying disks"

for bad in 0 invalid 99999999999999999999; do
  echo "MemTotal: $bad kB" >"$OMARCHY_MEMINFO"
  "$ROOT/bin/omarchy-apply-writeback"
  [[ ! -e $conf ]] || fail "invalid MemTotal left stale limits"
done
pass "invalid RAM readings restore the static fallback"
