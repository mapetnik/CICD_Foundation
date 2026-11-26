#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Use --values-file to select an input and --require-values to enforce deployment readiness.
# --list-placeholders reports the source fragment, including regional network folders.
# Stage 03 validates managed Gallery definitions and enabled image versions.
if ! command -v python >/dev/null; then
  echo '[FAIL] Python is required. Install the dependencies in scripts/ci-requirements.txt.' >&2
  exit 1
fi
exec python "$root/scripts/check_go_live_readiness.py" "$@"
