#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Resolve component keys from the recursively merged environment fragments.
exec "${PYTHON:-python}" "$root/scripts/resolve_deploy_targets.py" "$@"
