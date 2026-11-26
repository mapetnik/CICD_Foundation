"""Generate the placeholder inventory and list unresolved configuration values."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re

import yaml

from environment_config import EnvironmentLoader


ROOT = Path(__file__).resolve().parents[1]
TOKEN = re.compile(r"__[A-Z0-9]+(?:_[A-Z0-9]+)*__")
STAGE_NAMES = {
    "00": "Tenant Identity and Security", "01": "Tenant Intune", "02": "Network",
    "03": "Platform Ops", "04": "AVD", "05": "Windows 365",
}
FRAGMENT_STAGES = {
    "00-identity-security": "00", "01-intune-endpoints": "01", "01-network": "02",
    "02-platform-ops": "03", "03-shared-images": "03", "04-compute-vms": "03",
    "05-ai-services": "03", "06-avd": "04", "07-w365": "05",
}


@dataclass(frozen=True)
class Entry:
    token: str
    file: str
    key: str
    scope: str
    stages: tuple[str, ...]
    active: bool
    conditional: bool


def occurrences(node, path=(), active=True, conditional=False):
    if isinstance(node, dict):
        conditional = conditional or isinstance(node.get("enabled"), bool)
        active = active and node.get("enabled") is not False
        for key, value in node.items():
            child = (*path, str(key))
            if isinstance(key, str):
                for token in TOKEN.findall(key):
                    yield token, ".".join(child), active, conditional
            yield from occurrences(value, child, active, conditional)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from occurrences(value, (*path, str(index)), active, conditional)
    elif isinstance(node, str):
        for token in TOKEN.findall(node):
            yield token, ".".join(path), active, conditional


def scan(root=ROOT):
    for folder in ("environments", "bootstrap"):
        for path in sorted((root / folder).rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            text = path.read_text(encoding="ascii")
            if folder == "bootstrap":
                scope, stages = "tenant", ("00", "01", "02", "03", "04", "05")
            else:
                scope = relative.parts[1] if len(relative.parts) > 2 else "tenant"
                stage = FRAGMENT_STAGES.get(relative.parts[2])
                stages = (stage,) if stage else (("00", "01") if scope == "tenant" else ("02", "03", "04", "05"))
            parsed = None
            if path.suffix in {".yaml", ".yml"}:
                parsed = yaml.load(text, Loader=EnvironmentLoader)
            elif path.suffix == ".json":
                parsed = json.loads(text)
            seen = set()
            for token, key, active, conditional in occurrences(parsed):
                seen.add(token)
                yield Entry(token, relative.as_posix(), key, scope, stages, active, conditional)
            for token in sorted(set(TOKEN.findall(text)) - seen):
                yield Entry(token, relative.as_posix(), "Script or comment", scope, stages, True, False)


def expected_format(token):
    formats = {
        "SECRET_URI": "Versioned Key Vault URI, e.g. https://vault-example.vault.azure.net/secrets/admin/<version>",
        "VAULT_ID": "Key Vault ARM ID, e.g. /subscriptions/<uuid>/resourceGroups/rg-example/providers/Microsoft.KeyVault/vaults/vault-example",
        "IMAGE_DEFINITION_ID": "Gallery image definition ARM ID ending in galleries/gallery-example/images/image-example",
        "MANAGED_IMAGE_ID": "Compute image ARM ID ending in Microsoft.Compute/images/image-example",
        "PRIVATE_DNS_ZONE_ID": "Private DNS zone ARM ID ending in Microsoft.Network/privateDnsZones/privatelink.file.core.windows.net",
        "LOG_ANALYTICS_WORKSPACE_ID": "Workspace ARM ID ending in Microsoft.OperationalInsights/workspaces/law-example",
        "CLOUD_PC_IMAGE_ID": "Intune gallery or custom image ID from deviceManagement/virtualEndpoint/galleryImages",
        "UPN": "Entra principal name, e.g. emergency@example.org",
        "EMAIL": "Mailbox address, e.g. ops@example.org",
        "FQDN": "Fully qualified DNS name, e.g. corp.example.org",
        "AD_DOMAIN_NAME": "AD DNS name, e.g. corp.example.org",
        "AD_DOMAIN_JOIN_USER": "Delegated domain join UPN, e.g. joiner@corp.example.org",
        "OU_PATH": "LDAP distinguished name, e.g. OU=Devices,DC=corp,DC=example,DC=org",
        "SSH_PUBLIC_KEY": "OpenSSH public key, e.g. ssh-ed25519 <base64-key>",
        "NVA_PUBLISHER": "Marketplace publisher, e.g. fortinet",
        "NVA_OFFER": "Marketplace offer, e.g. fortinet_fortigate-vm_v5",
        "NVA_SKU": "Marketplace SKU, e.g. fortinet_fg-vm",
        "RESOURCE_GROUP": "Azure resource group name, e.g. rg-we-test-network",
        "NETWORK_RG": "Azure resource group name, e.g. rg-we-test-network",
        "RG_NAME": "Azure resource group name, e.g. rg-test-tfstate",
        "VNET_NAME": "Azure VNet name, e.g. we-test-vnet-spoke-1",
        "STORAGE_ACCOUNT": "3-24 lowercase letters or digits, e.g. sttesttfstate01",
        "CONTAINER_NAME": "Lowercase blob container name, e.g. tfstate",
        "COMPANY_CODE": "Short lowercase alphanumeric prefix, e.g. contoso",
        "COUNTRY_CODE": "ISO 3166-1 alpha-2 code, e.g. US",
        "COST_CENTER": "Finance tag, e.g. CC-1042",
        "GITHUB_ORG": "GitHub organization login, e.g. contoso",
        "GITHUB_REPO": "GitHub repository name, e.g. foundation",
        "REVIEWER_USERNAME": "GitHub user login, e.g. release-reviewer",
        "ID": "UUID, e.g. 12345678-1234-1234-1234-123456789abc",
    }
    for suffix, example in formats.items():
        if token[:-2].endswith(suffix):
            return example
    raise ValueError(f"Add an expected format for {token}")


def markdown(root=ROOT):
    lines = [
        "# Placeholder inventory", "",
        "This inventory covers environment fragments and bootstrap templates.",
        "Copy the matching example under `config-values/` to maintain the ignored scope file.",
        "Rows under `environments/<scope>/` define that scope's example key inventory.",
        "Bootstrap-only inputs belong to the bootstrap procedures.",
        "See the [central scope values guide](../config-values/README.md) for schema and protected CI injection.",
        "Always-for-stage entries include shared configuration and bootstrap inputs needed when running the corresponding procedure.",
        "Regenerate with `python scripts/placeholder_inventory.py > docs/placeholder-inventory.md` using an ASCII shell.",
    ]
    entries = sorted(set(scan(root)), key=lambda row: (row.token, row.file, row.key))
    for scope, title in (("tenant", "Global / Tenant"), ("test", "Test"), ("prod", "Prod")):
        lines += ["", f"## {title}"]
        for stage, name in STAGE_NAMES.items():
            selected = [row for row in entries if row.scope == scope and stage in row.stages]
            if not selected:
                continue
            lines += [
                "", f"### Stage {stage} - {name}", "",
                "| Placeholder Token | Target File(s) | YAML Key Path | Stack / Stage | Required When | Expected Format & Example |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
            for entry in selected:
                required = "Only when enabled: true" if entry.conditional else "Always for Stage"
                lines.append(f"| `{entry.token}` | `{entry.file}` | `{entry.key}` | {name} / {stage} | {required} | {expected_format(entry.token)} |")
    return "\n".join(lines) + "\n"


def list_placeholders(root, scope, stage):
    for entry in scan(root):
        if entry.file.startswith("environments/") and (scope == "all" or entry.scope == scope):
            if stage == "all" or stage in entry.stages:
                status = "ACTIVE" if entry.active else "DORMANT"
                stages = ",".join(entry.stages) if stage == "all" else stage
                print(f"[{status}] {entry.scope} Stage {stages} {entry.file} {entry.key} = {entry.token}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    if parser.parse_args().write:
        (ROOT / "docs/placeholder-inventory.md").write_text(markdown(), encoding="ascii", newline="\n")
    else:
        print(markdown(), end="")
