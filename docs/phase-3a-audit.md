# Phase 3A repository audit

## A. Scope

The audit started on branch `main` at `72a911d`. The worktree already contained tracked changes and untracked runner implementation files. The inventory covered 69 Terraform configuration files and 16 HCL mock-test files, 27 Python files, 15 Bash scripts, 39 YAML files including nine workflows, and 18 Markdown files before this report.

## B. Findings

| Severity | Status | Finding |
| --- | --- | --- |
| High | Closed offline | The separate `initialize` job requires recorded Environment approval and uses the temporary provisioning OIDC identity. It validates readiness and a dedicated saved plan, verifies scoped runtime grants, publishes the digest-checked ZIP to all three Flex apps through OneDeploy, then verifies the lock and the regular operator's RBAC before initializing admission. |
| Medium | Open | Reaper reports instances absent from its registration inventory. An operator must reconcile these observations if normal Control registration fails. An unacknowledged flush on a VM that still reports successful provisioning can also leave cleanup pending. |
| Medium | Corrected locally | The VM bootstrap exited after the listener returned. It never called the private log acknowledgement endpoint, leaving normal cleanup without the flush evidence required by Reaper. |
| Low | Corrected | The permissions guide attributed assignment writes to the regular operator. The canary guide described an Azure Monitor Agent path where the bootstrap uses the private Control endpoint. |
| Informational | Open | Local Terraform and Python caches are ignored. Local scanners were unavailable. Workflow YAML parsing provides syntax coverage only. |

## C. Corrections

The VM bootstrap requests a fresh managed-identity token and attestation after the listener exits. It submits the listener exit status and requires the Control acknowledgement. The request uses the listener status as diagnostic data and excludes raw job logs. The README, permissions guide and canary runbook now describe the central YAML layout and the relevant runtime and authorization paths.

The ordinary deployment plan guard rejects runner creation. Initial provisioning
uses the existing Platform Ops state and applies the exact checked plan. The
approval job delegates runtime assignments separately, once the Function
principals exist. The receipt table is deployed through ARM so the deployment
storage account can keep Shared Key disabled. The packaged public IMDS signer
bundle and source ZIP are pinned by SHA-256.

## D. Architecture boundaries

The six roots retain their independent states. The audit used local files and mocked providers and preserved existing OIDC definitions, test fixtures, shared resources and Management Lock configuration. Both environment files retain `github_vmss_runners.enabled: false`. Phase 3B remains a separate approval.

## E. Executed checks

| Command | Result |
| --- | --- |
| `terraform fmt -check -recursive` | Passed |
| `terraform validate -no-color` | Passed for all six roots using the provider installations initialized without a backend during the initial audit |
| `bash scripts/validate-domain-config.sh` | Passed for tenant, test and prod with the repository defaults |
| `python -B -m unittest discover -s scripts/tests -p 'test_*.py'` | 65 passed |
| `terraform test -no-color` in all eleven directories containing mock suites | 49 passed |
| `bash -n` | Passed for all 17 scripts |
| PyYAML workflow parsing | Nine workflows parsed |
| `git diff --check` | Passed |

The full suite confirmed 114 tests. The existing Python integration test
exercises the runtime's log acknowledgement gate through mocks. The VM shell
entry point received a Bash syntax check. Gitleaks, Checkov, Trivy, actionlint
and ShellCheck were unavailable during the initial audit.

## F. Decision

**Audit-ready for Phase 3A.** The High provisioning finding is closed for the
offline gate. Effective Azure RBAC, OneDeploy delivery to private storage and
management lock behavior remain Phase 3B evidence. Both runner defaults were
verified as `enabled: false`. The final audit commit and tag remain pending.

## G. Commit and tag candidate

The reviewed worktree contains 87 candidate files, including the pending Phase 3A changes already present at the start of the audit. The tag applies to the resulting commit.

<details>
<summary>Exact file list</summary>

```
.github/workflows/deploy.yml
.github/workflows/deploy.yml
.github/workflows/drift-detection.yml
.github/workflows/runner-admin.yml
bootstrap/azure-custom-role.json
bootstrap/bootstrap-all.sh
bootstrap/runner-bootstrap-role.json
bootstrap/runner-runtime-roles.json
bootstrap/setup-azure-backend.sh
bootstrap/setup-github-oidc.sh
bootstrap/setup-github-repo.sh
bootstrap/setup-runner-rbac.sh
docs/deployment-guide.md
docs/module-implementation-guide.md
docs/phase-3a-audit.md
docs/runner-canary.md
docs/security-and-permissions.md
environments/prod/00-global.yaml
environments/prod/03-platform/
environments/prod/03-platform/shared-images/
environments/tenant/00-global.yaml
environments/tenant/00-tenant/
environments/test/00-global.yaml
environments/test/03-platform/
environments/test/03-platform/shared-images/
modules/04-avd/domain-avd-hostpool/tests/session-hosts.tftest.hcl
modules/03-platform/github-vmss-runners/functions.tf
modules/03-platform/github-vmss-runners/main.tf
modules/03-platform/github-vmss-runners/runtime/administration.py
modules/03-platform/github-vmss-runners/runtime/attestation.py
modules/03-platform/github-vmss-runners/runtime/azure_runtime.py
modules/03-platform/github-vmss-runners/runtime/bootstrap-vm.sh
modules/03-platform/github-vmss-runners/runtime/control.py
modules/03-platform/github-vmss-runners/runtime/function_app.py
modules/03-platform/github-vmss-runners/runtime/github_api.py
modules/03-platform/github-vmss-runners/runtime/host.json
modules/03-platform/github-vmss-runners/runtime/pool_lease.py
modules/03-platform/github-vmss-runners/runtime/pool_state.py
modules/03-platform/github-vmss-runners/runtime/pool_store.py
modules/03-platform/github-vmss-runners/runtime/reaper.py
modules/03-platform/github-vmss-runners/runtime/requirements.txt
modules/03-platform/github-vmss-runners/runtime/runner_lifecycle.py
modules/03-platform/github-vmss-runners/tests/model.tftest.hcl
modules/02-network/isolated-hub/tests/configuration.tftest.hcl
modules/04-avd/mw-fslogix/tests/identity-and-backup.tftest.hcl
README.md
scripts/bootstrap-azure-backend.sh
scripts/domain-matrix.sh
scripts/generate-backend-config.sh
scripts/guard-runner-plan.py
scripts/package-runner-runtime.py
scripts/require-runner-approval.sh
scripts/resolve-domain-runners.sh
scripts/runner-admin.sh
scripts/runner-destroy.py
scripts/runner-destroy.sh
scripts/runner-initialize.py
scripts/runner-initialize.sh
scripts/runner-topology.jq
scripts/tests/test_central_environment.py
scripts/tests/test_live_readiness.py
scripts/tests/test_runner_execution.py
scripts/tests/test_runner_initialize.py
scripts/tests/test_runner_lifecycle.py
scripts/tests/test_runner_plan_guard.py
scripts/tests/test_runner_pool_state.py
scripts/tests/test_runner_rbac.py
scripts/tests/test_runner_routing.py
scripts/tests/test_runner_topology.py
scripts/validate-domain-config.sh
scripts/verify-live-readiness.sh
stacks/04-avd/images.tf
stacks/02-network/runner-references.tf
stacks/02-network/tests/runner-references.tftest.hcl
stacks/03-platform/budgets.tf
stacks/03-platform/github-runner-monitoring.tf
stacks/03-platform/github-runners.tf
stacks/03-platform/main.tf
stacks/03-platform/tests/github-runners.tftest.hcl
tests/fixtures/module-identities.json
tests/fixtures/platform-budget.yaml
tests/fixtures/platform-ops.yaml
tests/fixtures/platform-runners.yaml
tests/fixtures/platform-runners-disabled.yaml
tests/fixtures/provider-mocks/avd-hostpool/azure.tfmock.hcl
tests/fixtures/provider-mocks/fslogix/azure.tfmock.hcl
tests/fixtures/runner-network-topology.yaml
```

</details>
