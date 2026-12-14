# Central scope values

Copy each example needed for your work to `tenant.yaml`, `test.yaml`, or
`prod.yaml` in this directory. Keep every key from the matching example and
leave dormant inputs as empty strings. Use the exact `schema_version: 1`
and `scope` headers. Test and prod carry their own copies of any shared
tenant identifiers they use. Keep those identifiers consistent with the
tenant file. The shared tenant backend uses the prod backend coordinates.

Values files accept configuration identifiers such as UUIDs, Azure resource
IDs, image SKUs, public SSH keys, and Key Vault secret URIs. Store passwords,
client secrets, private keys, and certificate material in Azure Key Vault or
protected CI secrets. Use a Key Vault URI for fields that reference a secret.

The loader rejects duplicate YAML keys, recursively merges global, scope and
domain fragments, validates the scope and complete key inventory, then substitutes
whole tokens in memory. It preserves scalar types. Missing or blank active
inputs stop preflight and identify the template and YAML path. The example
inventory covers the architecture YAML. Bootstrap-only role and script tokens
are setup parameters supplied by the bootstrap procedures.

```bash
python scripts/scope_values.py --security-gate
bash scripts/validate-domain-config.sh --scope test
bash scripts/check-go-live-readiness.sh --scope test --require-values
```

Use `--values-file /path/to/file.yaml` with the scoped checks for an explicit
file. By precedence, the loader uses the explicit path, the matching
`CONFIG_VALUES_TENANT_FILE`, `CONFIG_VALUES_TEST_FILE`, or
`CONFIG_VALUES_PROD_FILE` variable, then the ignored local file.

GitHub Actions accepts protected `CONFIG_VALUES_TENANT`,
`CONFIG_VALUES_TEST`, and `CONFIG_VALUES_PROD` secrets containing the file
text. Its injection action writes temporary, owner-only input files and
passes their paths to the loader. Subscription stacks also consume the
tenant file for tenant naming and identity settings. The tenant stack reads
the prod file for its existing shared backend.

CI jobs that transfer a saved plan between jobs require the protected
`TF_PLAN_ENCRYPTION_KEY` secret, a high-entropy single-line string of at
least 32 characters. Artifacts contain encrypted plans. Keep the same key
available to the matching plan and apply jobs through approval.

Internally managed image definitions, subnets, DNS zones, workspaces, and
service IDs are resolved from stable YAML references and Terraform State.
Operator values files contain only genuinely external or installation-specific
identifiers. Verify the tracked index with `git ls-files values/`; it contains
this guide and the three empty examples.
