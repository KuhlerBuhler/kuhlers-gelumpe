#!/usr/bin/env bash
# Install Ubuntu packages on a GitHub runner: sudo tools/ci/apt-install.sh pkg...
# kernel.org first (azure.archive.ubuntu.com was down 2026-11-11); if it is mid-sync and answers 404,
# retry with the runner's own mirror list.
set -u
list=/etc/apt/apt-mirrors.txt

install() {
  apt-get update -qq && apt-get install -y "$@"
}

if [ -f "$list" ]; then
  cp "$list" "$list.orig"
  echo http://mirrors.edge.kernel.org/ubuntu/ > "$list"
  install "$@" && exit 0
  echo "::warning::kernel.org mirror failed, retrying with the runner's own mirror list"
  cp "$list.orig" "$list"
fi
install "$@"
