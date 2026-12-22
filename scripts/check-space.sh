#!/bin/sh
set -eu
path=$1
while [ ! -d "$path" ]; do path=$(dirname "$path"); done
free=$(df -Pk "$path" | awk 'END {print $4}')
if [ "$free" -lt "$(($2 * 1024))" ]; then
    echo "Insufficient free space on $path (need $2 MiB)" >&2
    exit 1
fi
