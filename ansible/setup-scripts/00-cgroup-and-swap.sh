#!/bin/bash
set -euo pipefail

CGROUP_FLAGS="cgroup_enable=cpuset cgroup_enable=memory cgroup_memory=1 swapaccount=1"

# Support both classic (/boot/firmware/cmdline.txt) and Ubuntu 26.04 A/B piboot-try layouts (current/ and new/)
for f in /boot/firmware/cmdline.txt /boot/firmware/current/cmdline.txt /boot/firmware/new/cmdline.txt; do
  if [ -f "$f" ] && ! grep -qF "cgroup_enable=memory" "$f"; then
    sudo sed -i "1s|\$| ${CGROUP_FLAGS}|" "$f"
  fi
done
