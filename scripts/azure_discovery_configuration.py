"""Generate a protected, discovery-only collector configuration without cloud access."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from azure_collector_preflight import ROOT, export_directory, prepare
from azure_storage_discovery import discovery_configuration
from plan_manifest import strict_json


def generate(directory, tenant, collector, test, prod, reference):
    directory = export_directory(str(directory), ROOT)
    check = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                            str(ROOT / "scripts" / "azure_evidence_protection.ps1"), "-Path", str(directory)],
                           capture_output=True)
    if check.returncode:
        raise ValueError("Evidence directory protection verification failed")
    config = discovery_configuration(tenant, collector, {"test": test, "prod": prod}, reference)
    config["export_directory"] = str(directory)
    config["phase"] = "subscription_storage_discovery"
    if prepare(config) != config:
        raise ValueError("Discovery configuration failed collector preflight")
    path = directory / "discovery-collector-config.json"
    with path.open("x", encoding="utf-8") as file:
        json.dump(config, file, indent=2, sort_keys=True)
        file.write("\n")
    saved = strict_json(path.read_bytes())
    if saved != config or prepare(saved) != config:
        raise ValueError("Saved discovery configuration failed validation")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("directory", "tenant", "collector", "test", "prod", "reference"):
        parser.add_argument("--" + option, required=True)
    args = parser.parse_args()
    try:
        print(generate(Path(args.directory), args.tenant, args.collector, args.test, args.prod, args.reference))
    except (ValueError, OSError) as error:
        print(f"Discovery configuration failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
