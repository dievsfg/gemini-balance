#!/usr/bin/env bash
# Build the test image and run the suite with no network access.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -q --target test -t gemini-balance:test . >/dev/null
docker run --rm --network none gemini-balance:test python -m pytest -q -p no:cacheprovider "${@:-tests}"
