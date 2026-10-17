#!/bin/sh
# Read-only preparation status. Never creates resources or starts containers.
set -eu
python -m services.trading.bplus.w2 preflight
