#!/usr/bin/env bash
set -euo pipefail

: "${RUNNER_CONTROL_URL:?Set the private Control App HTTPS URL}"
: "${RUNNER_CONTROL_AUDIENCE:?Set the Entra application resource URI}"
: "${RUNNER_HOME:?Set the directory containing the pinned GitHub runner}"

[[ "$RUNNER_CONTROL_URL" =~ ^https://[a-z0-9-]+[.]azurewebsites[.]net$ ]] || exit 2
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}169.254.169.254"

log() { logger -t github-vmss-runner -- "$1"; }
trap 'log "runner_bootstrap_failed"' ERR
metadata="http://169.254.169.254/metadata"

access_token() {
  curl --disable --silent --show-error --fail --max-time 15 -H 'Metadata: true' -G \
    "$metadata/identity/oauth2/token" --data-urlencode 'api-version=2018-02-01' \
    --data-urlencode "resource=$RUNNER_CONTROL_AUDIENCE" | jq -er '.access_token'
}
vm_id=$(curl --disable --silent --show-error --fail --max-time 15 -H 'Metadata: true' \
  "$metadata/instance/compute/vmId?api-version=2021-02-01&format=text")
control() {
  local route="$1"
  # Send credentials on a separate file descriptor instead of command-line arguments.
  curl --disable --silent --show-error --fail --max-time 30 \
    --header @/dev/fd/3 -H 'Content-Type: application/json' \
    --data-binary @- "$RUNNER_CONTROL_URL/api/$route" 3<<<"Authorization: Bearer $token"
}
attested_request() {
  local challenge nonce document
  challenge=$(printf '%s' "$vm_id" | jq -Rc '{vm_id: .}' | control bootstrap/challenge) || return
  nonce=$(jq -er '.nonce | select(test("^[0-9]{1,10}$"))' <<<"$challenge") || return
  document=$(curl --disable --silent --show-error --fail --max-time 15 -H 'Metadata: true' -G \
    "$metadata/attested/document" --data-urlencode 'api-version=2020-09-01' --data-urlencode "nonce=$nonce") || return
  jq -c --argjson challenge "$challenge" '{challenge_id: $challenge.id, document: .}' <<<"$document"
}

token=$(access_token)
jit=$(attested_request |
  control bootstrap/jit | jq -er '.encoded_jit_config')
unset token
cd "$RUNNER_HOME"
log "runner_listener_start"
status=0
./run.sh --jitconfig "$jit" || status=$?
unset jit
log "runner_listener_exit"

token=$(access_token)
attested_request |
  jq -c --argjson status "$status" '. + {diagnostics: ("runner_listener_exit status=" + ($status | tostring))}' |
  control bootstrap/logs | jq -e '.flushed == true' >/dev/null
unset token
exit "$status"
