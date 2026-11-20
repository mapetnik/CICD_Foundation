#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
test_root="$(mktemp -d)"
cleanup() {
  rm -f -- "${test_root}/scripts/scaffold.sh" \
    "${test_root}/environments/qa.yaml" "${test_root}/environments/stage.yaml" \
    "${test_root}/environments/qa.original" "${test_root}/environments/stage.original"
  for name in main variables backend providers outputs; do
    rm -f -- "${test_root}/templates/stack/${name}.tf.tmpl" "${test_root}/stacks/06-example/${name}.tf"
  done
  rm -f -- "${test_root}/templates/environment.yaml.tmpl" "${test_root}/templates/stack/config.yaml.tmpl"
  for name in main variables versions outputs; do
    rm -f -- "${test_root}/templates/module/${name}.tf.tmpl" "${test_root}/modules/service/${name}.tf"
  done
  rmdir "${test_root}/stacks/06-example" 2>/dev/null || true
  rmdir "${test_root}/modules/service" 2>/dev/null || true
  rmdir "${test_root}/templates/stack" "${test_root}/templates/module" "${test_root}/templates" "${test_root}/modules" \
    "${test_root}/scripts" "${test_root}/environments" "${test_root}/stacks" "${test_root}"
}
trap cleanup EXIT

mkdir -p "${test_root}/scripts" "${test_root}/environments" "${test_root}/stacks" "${test_root}/modules"
cp "${root}/scripts/scaffold.sh" "${test_root}/scripts/"
cp -R "${root}/templates" "${test_root}/templates"
scaffold="${test_root}/scripts/scaffold.sh"
for environment in qa stage; do
  bash "${scaffold}" environment "${environment}" company de westeurope weu 1234 team \
    tenant subscription rg-state accountstate tfstate
done
bash "${scaffold}" stack 06 example app 001 qa stage
bash "${scaffold}" module service

for environment in qa stage; do
  config="${test_root}/environments/${environment}.yaml"
  yq -e '.stacks.example.enabled == false and .stacks.example.stack == "06-example" and .stacks.example.workload == "app" and .stacks.example.instance == "001"' "${config}" >/dev/null
done
grep -q 'owned by service' "${test_root}/modules/service/main.tf"
if grep -R '{{' "${test_root}/environments" "${test_root}/stacks" "${test_root}/modules"; then
  echo "ERROR: an unresolved placeholder remains." >&2
  exit 1
fi

cp "${test_root}/environments/qa.yaml" "${test_root}/environments/qa.original"
expect_failure() {
  if bash "${scaffold}" "$@"; then
    echo "ERROR: scaffolding unexpectedly succeeded: $*" >&2
    exit 1
  fi
}
expect_failure stack 07 example app 001 qa stage
expect_failure stack 06 other app 001 qa
expect_failure stack 08 other app 001 qa qa
expect_failure module service
expect_failure environment qa company de westeurope weu 1234 team tenant subscription rg-state accountstate tfstate
cp "${test_root}/environments/stage.yaml" "${test_root}/environments/stage.original"
yq -i 'del(.global.location)' "${test_root}/environments/stage.yaml"
expect_failure stack 09 other app 001 qa stage
[[ ! -e "${test_root}/stacks/09-other" ]]
cmp "${test_root}/environments/qa.yaml" "${test_root}/environments/qa.original"
rm "${test_root}/environments/qa.original" "${test_root}/environments/stage.original"
echo "Scaffolding checks passed."
