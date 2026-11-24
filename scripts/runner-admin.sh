#!/usr/bin/env bash
set -euo pipefail

: "${RUNNER_CONTROL_URL:?Set the private Control URL}"
: "${RUNNER_CONTROL_AUDIENCE:?Set the Control Entra resource URI}"
[[ "$RUNNER_CONTROL_URL" =~ ^https://[a-z0-9-]+[.]azurewebsites[.]net$ ]] || exit 2
case "${1:-}" in
  drain|suspend|observe|resume) ;;
  *) echo "Usage: $0 {drain|suspend|observe|resume}" >&2; exit 2 ;;
esac

token=$(az account get-access-token --resource "$RUNNER_CONTROL_AUDIENCE" --query accessToken -o tsv)
curl --disable --fail --silent --show-error --max-time 60 \
  --header @/dev/fd/3 --request POST "$RUNNER_CONTROL_URL/api/admin/$1" \
  3<<<"Authorization: Bearer $token"
