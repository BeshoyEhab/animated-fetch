#!/bin/sh
# Record demo/demo.cast (requires asciinema and an installed animated-fetch).
set -eu
cd "$(dirname "$0")/.."
mkdir -p demo
asciinema rec -f asciicast-v2 --overwrite \
  -c "timeout 5s animated-fetch --art mug --info scripts/demo-info.sh" \
  demo/demo.cast
