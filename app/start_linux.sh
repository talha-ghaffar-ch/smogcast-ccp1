#!/usr/bin/env bash
# start_linux.sh -- start SmogCast:   bash app/start_linux.sh
# The Word report needs two packages:  sudo apt install python3-docx python3-matplotlib
cd "$(dirname "$0")" && exec python3 server.py "$@"
