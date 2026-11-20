#!/usr/bin/env bash
#
# Create an environment or a generic, disabled Azure resource-group stack.
# Run without arguments for usage. Requires mikefarah/yq v4.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATES="${REPO_ROOT}/templates"

usage() {
  echo "Usage:" >&2
  echo "  $0 environment <env> <company> <country> <location> <location-short> <cost-center> <owner> <tenant-id> <subscription-id> <state-rg> <state-account> <state-container>" >&2
  echo "  $0 stack <two-digit-id> <stack-name> <workload> <instance> <env> [env ...]" >&2
  echo "  $0 module <module-name>" >&2
  exit 1
}

if ! command -v yq >/dev/null 2>&1; then
  echo "ERROR: mikefarah/yq v4 is required." >&2
  exit 1
fi

valid_slug() {
  [[ "$1" =~ ^[a-z][a-z0-9]*(-[a-z0-9]+)*$ ]]
}

command="${1:-}"
if [[ $# -gt 0 ]]; then shift; fi

case "${command}" in
  environment)
    [[ $# -eq 12 ]] || usage
    valid_slug "$1" || { echo "ERROR: invalid environment name." >&2; exit 1; }
    for value in "$@"; do
      [[ -n "${value}" && "${value}" != *'{{'* && "${value}" != *$'\n'* && "${value}" != *$'\r'* ]] || {
        echo "ERROR: values must be nonempty and contain no placeholders or newlines." >&2
        exit 1
      }
    done
    export SCAFFOLD_ENV="$1" SCAFFOLD_COMPANY="$2" SCAFFOLD_COUNTRY="$3"
    export SCAFFOLD_LOCATION="$4" SCAFFOLD_LOCATION_SHORT="$5"
    export SCAFFOLD_COST_CENTER="$6" SCAFFOLD_OWNER="$7"
    export SCAFFOLD_TENANT_ID="$8" SCAFFOLD_SUBSCRIPTION_ID="$9"
    shift 9
    export SCAFFOLD_STATE_RG="$1" SCAFFOLD_STATE_ACCOUNT="$2" SCAFFOLD_STATE_CONTAINER="$3"
    output="${REPO_ROOT}/environments/${SCAFFOLD_ENV}.yaml"
    [[ ! -e "${output}" ]] || { echo "ERROR: ${output} already exists." >&2; exit 1; }
    rendered=$(yq '
      .global.environment = strenv(SCAFFOLD_ENV) |
      .global.company_code = strenv(SCAFFOLD_COMPANY) |
      .global.country_code = strenv(SCAFFOLD_COUNTRY) |
      .global.location = strenv(SCAFFOLD_LOCATION) |
      .global.location_short = strenv(SCAFFOLD_LOCATION_SHORT) |
      .global.tags.cost_center = strenv(SCAFFOLD_COST_CENTER) |
      .global.tags.owner = strenv(SCAFFOLD_OWNER) |
      .global.tenant_id = strenv(SCAFFOLD_TENANT_ID) |
      .global.subscription_id = strenv(SCAFFOLD_SUBSCRIPTION_ID) |
      .global.state.location = strenv(SCAFFOLD_LOCATION) |
      .global.state.resource_group_name = strenv(SCAFFOLD_STATE_RG) |
      .global.state.storage_account_name = strenv(SCAFFOLD_STATE_ACCOUNT) |
      .global.state.container_name = strenv(SCAFFOLD_STATE_CONTAINER)
    ' "${TEMPLATES}/environment.yaml.tmpl")
    (set -o noclobber; printf '%s\n' "${rendered}" > "${output}")
    echo "Created ${output}."
    ;;
  stack)
    [[ $# -ge 5 ]] || usage
    stack_id="$1"; stack_name="$2"; workload="$3"; instance="$4"; shift 4
    [[ "${stack_id}" =~ ^[0-9]{2}$ && "${instance}" =~ ^[a-z0-9]+$ ]] && valid_slug "${stack_name}" && valid_slug "${workload}" || {
      echo "ERROR: use a two-digit ID, lowercase slug names, and an alphanumeric instance." >&2
      exit 1
    }
    export SCAFFOLD_KEY="${stack_name//-/_}"
    target="${REPO_ROOT}/stacks/${stack_id}-${stack_name}"
    [[ ! -e "${target}" ]] || { echo "ERROR: ${target} already exists." >&2; exit 1; }
    for existing in "${REPO_ROOT}/stacks/${stack_id}-"*; do
      [[ ! -e "${existing}" ]] || { echo "ERROR: stack ID ${stack_id} is already in use." >&2; exit 1; }
    done
    environments=("$@")
    declare -A seen_environments=()
    for environment in "${environments[@]}"; do
      valid_slug "${environment}" || { echo "ERROR: invalid environment ${environment}." >&2; exit 1; }
      [[ -z "${seen_environments[${environment}]:-}" ]] || {
        echo "ERROR: environment ${environment} was supplied more than once." >&2
        exit 1
      }
      seen_environments["${environment}"]=1
      config="${REPO_ROOT}/environments/${environment}.yaml"
      [[ -f "${config}" ]] || { echo "ERROR: ${config} not found." >&2; exit 1; }
      [[ "$(yq -r '.global.environment' "${config}")" == "${environment}" ]] || {
        echo "ERROR: ${config} has a different global.environment." >&2
        exit 1
      }
      for field in company_code country_code location location_short; do
        yq -e ".global.${field}" "${config}" >/dev/null || {
          echo "ERROR: ${config} requires global.${field}." >&2
          exit 1
        }
      done
      yq -e '.global.tags | tag == "!!map"' "${config}" >/dev/null || {
        echo "ERROR: ${config} requires global.tags." >&2
        exit 1
      }
      yq -e '.stacks | tag == "!!map"' "${config}" >/dev/null || {
        echo "ERROR: ${config} requires a stacks map." >&2
        exit 1
      }
      [[ "$(yq -r '.stacks | has(strenv(SCAFFOLD_KEY))' "${config}")" == "false" ]] || {
        echo "ERROR: ${SCAFFOLD_KEY} already exists in ${config}." >&2
        exit 1
      }
    done

    stage=$(mktemp -d "${REPO_ROOT}/stacks/.scaffold.XXXXXXXX")
    cleanup() {
      for environment in "${environments[@]}"; do
        rm -f -- "${stage}/${environment}.yaml" "${stage}/${environment}.original.yaml" "${stage}/${environment}.rendered.yaml"
      done
      rm -f -- "${stage}/config.yaml"
      for name in main variables backend providers outputs; do rm -f -- "${stage}/stack/${name}.tf"; done
      if [[ -d "${stage}/stack" ]]; then rmdir -- "${stage}/stack"; fi
      rmdir -- "${stage}"
    }
    trap cleanup EXIT
    mkdir "${stage}/stack"
    for name in main variables backend providers outputs; do
      sed -e "s/{{STACK_ID}}/${stack_id}/g" -e "s/{{STACK_NAME}}/${stack_name}/g" \
        -e "s/{{STACK_KEY}}/${SCAFFOLD_KEY}/g" \
        "${TEMPLATES}/stack/${name}.tf.tmpl" > "${stage}/stack/${name}.tf"
    done
    sed -e "s/{{STACK_ID}}/${stack_id}/g" -e "s/{{STACK_NAME}}/${stack_name}/g" \
      -e "s/{{WORKLOAD}}/${workload}/g" -e "s/{{INSTANCE}}/${instance}/g" \
      "${TEMPLATES}/stack/config.yaml.tmpl" > "${stage}/config.yaml"
    for environment in "${environments[@]}"; do
      config="${REPO_ROOT}/environments/${environment}.yaml"
      cp -p -- "${config}" "${stage}/${environment}.original.yaml"
      cp -p -- "${config}" "${stage}/${environment}.yaml"
      yq eval-all '(select(fileIndex == 0)) as $base | (select(fileIndex == 1)) as $new | $base | .stacks[strenv(SCAFFOLD_KEY)] = $new' \
        "${config}" "${stage}/config.yaml" > "${stage}/${environment}.rendered.yaml"
      cat "${stage}/${environment}.rendered.yaml" > "${stage}/${environment}.yaml"
      rm -- "${stage}/${environment}.rendered.yaml"
    done
    for environment in "${environments[@]}"; do
      cmp -s -- "${REPO_ROOT}/environments/${environment}.yaml" "${stage}/${environment}.original.yaml" || {
        echo "ERROR: ${environment}.yaml changed during scaffolding; no files were installed." >&2
        exit 1
      }
    done
    mkdir -- "${target}"
    for name in main variables backend providers outputs; do
      mv -- "${stage}/stack/${name}.tf" "${target}/${name}.tf"
    done
    for environment in "${environments[@]}"; do
      cmp -s -- "${REPO_ROOT}/environments/${environment}.yaml" "${stage}/${environment}.original.yaml" || {
        echo "ERROR: ${environment}.yaml changed during installation; inspect ${target} and all selected environments." >&2
        exit 1
      }
      mv -- "${stage}/${environment}.yaml" "${REPO_ROOT}/environments/${environment}.yaml"
    done
    echo "Created ${target}; its switches are disabled in: ${environments[*]}."
    ;;
  module)
    [[ $# -eq 1 ]] || usage
    valid_slug "$1" || { echo "ERROR: invalid module name." >&2; exit 1; }
    target="${REPO_ROOT}/modules/$1"
    mkdir -- "${target}"
    for template in "${TEMPLATES}/module/"*.tmpl; do
      name="${template##*/}"
      sed "s/{{MODULE_NAME}}/$1/g" "${template}" > "${target}/${name%.tmpl}"
    done
    echo "Created ${target}."
    ;;
  *) usage ;;
esac
