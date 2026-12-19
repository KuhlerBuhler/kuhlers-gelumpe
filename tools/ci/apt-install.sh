#!/usr/bin/env bash
# Install Ubuntu packages on a GitHub runner: sudo tools/ci/apt-install.sh pkg...
# kernel.org stalled mid-download (2026-12-19) and azure was down (2026-11-11): two mirrors, bounded attempts.
set -u
opts=(-o Acquire::Retries=3 -o Acquire::http::Timeout=30)

# use <mirror>...: point apt at these Ubuntu mirrors, in order
use() {
  [ -f /etc/apt/apt-mirrors.txt ] && printf '%s\n' "$@" > /etc/apt/apt-mirrors.txt
  for f in /etc/apt/sources.list /etc/apt/sources.list.d/ubuntu.sources; do
    [ -f "$f" ] && sed -i -E "s#https?://(mirrors\.edge\.kernel\.org|azure\.archive\.ubuntu\.com|archive\.ubuntu\.com)/ubuntu/?#$1#g" "$f"
  done
}

install() {
  timeout 240 apt-get "${opts[@]}" update -qq && timeout 240 apt-get "${opts[@]}" install -y "$@"
}

use http://azure.archive.ubuntu.com/ubuntu/ http://archive.ubuntu.com/ubuntu/
install "$@" && exit 0
echo "::warning::apt install failed, retrying with archive.ubuntu.com first"
use http://archive.ubuntu.com/ubuntu/ http://azure.archive.ubuntu.com/ubuntu/
install "$@"
