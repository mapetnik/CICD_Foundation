"""Read Terraform state without taking an Azure Blob lease."""

from datetime import datetime, timezone
from pathlib import Path
import json
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from deployment_contract import binding, environment_registry
from plan_manifest import check_backend, check_state, digest, strict_json, timestamp


def _mapping(value):
    if not isinstance(value, dict):
        raise ValueError("Invalid dependency configuration")
    return value


def _enabled(value, default=False):
    flag = _mapping(value).get("enabled", default)
    if type(flag) is not bool:
        raise ValueError("Invalid dependency activation flag")
    return flag


def dependency_keys(scope, stack, config):
    """Return every declared upstream state key for this target domain.

    State dependencies are a registry contract, not an inference from optional
    YAML blocks.  This makes a missing upstream state fail before planning and
    makes every saved plan stale when an upstream generation changes.
    """
    binding(scope, stack)
    graph = environment_registry()["dependencies"]
    return {name: binding(scope, name)[1] for name in graph[stack]}


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_failure_category(stderr):
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    detail = stderr.lower() if isinstance(stderr, str) else ""
    if any(value in detail for value in ("authorization", "authentication", "permission")):
        return "authorization denied"
    if any(value in detail for value in ("name resolution", "could not connect", "connection refused",
                                         "connection timed out", "network is unreachable")):
        return "endpoint unreachable"
    if any(value in detail for value in ("blobnotfound", "containernotfound", "resourcenotfound",
                                         "specified blob does not exist")):
        return "blob missing"
    return "Azure CLI request failed"


def read_fingerprint(backend, *, invoke=subprocess.run, outputs=None):
    """Use Entra-authenticated HEAD and a conditional GET against the exact blob."""
    if outputs is not None and (not isinstance(outputs, (list, tuple)) or
                                any(not isinstance(name, str) or not name for name in outputs) or
                                len(set(outputs)) != len(outputs)):
        raise ValueError("Invalid requested state outputs")
    check_backend(backend, backend["key"])
    args = [
        "--auth-mode", "login", "--only-show-errors", "--output", "json",
        "--subscription", backend["subscription_id"], "--account-name", backend["storage_account_name"],
        "--container-name", backend["container_name"], "--name", backend["key"],
    ]

    def request(action, *extra):
        try:
            result = invoke(["az", "storage", "blob", action, *args, *extra],
                            capture_output=True, check=False, timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("State blob read timed out") from exc
        if result.returncode:
            raise ValueError(f"State blob could not be read: {_read_failure_category(result.stderr)}")
        return strict_json(result.stdout)

    def properties():
        result = request("show")
        props = result["properties"]
        lease = props.get("lease") or {}
        if lease.get("status") != "unlocked" or lease.get("state") not in {"available", "expired", "broken"}:
            raise ValueError("State blob lease is active or indeterminate")
        if not props.get("etag") or type(props.get("contentLength")) is not int or props["contentLength"] <= 0:
            raise ValueError("State blob is empty or lacks concurrency metadata")
        version = result.get("versionId")
        if version is not None and not isinstance(version, str):
            raise ValueError("Invalid state blob version")
        return props, version

    try:
        initial, initial_version = properties()
        with TemporaryDirectory() as directory:
            target = Path(directory) / "state"
            request("download", "--file", str(target), "--if-match", initial["etag"], "--no-progress")
            contents = target.read_bytes()
        final, final_version = properties()
        if (initial["etag"] != final["etag"] or initial_version != final_version
                or len(contents) != initial["contentLength"]):
            raise ValueError("State blob changed while reading")
        state = strict_json(contents)
        if (not isinstance(state, dict) or state.get("version") != 4
                or not isinstance(state.get("resources"), list) or not isinstance(state.get("outputs"), dict)):
            raise ValueError("Unexpected Terraform state format")
        fingerprint = {"backend": backend, "lineage": state["lineage"], "serial": state["serial"],
                       "content_sha256": digest(contents), "etag": final["etag"], "captured_at": utc_now()}
        if final_version:
            fingerprint["version_id"] = final_version
        check_state(fingerprint, backend, timestamp(fingerprint["captured_at"]))
        if outputs is None:
            return fingerprint
        selected = {}
        for name in outputs:
            entry = state["outputs"].get(name)
            if not isinstance(entry, dict) or entry.get("sensitive") is not False or "value" not in entry:
                raise ValueError("Requested state output is missing or sensitive")
            selected[name] = entry["value"]
        return fingerprint, selected
    except (KeyError, TypeError, OSError, UnicodeError) as exc:
        raise ValueError("Invalid state blob response") from exc


def snapshot(scope, stack, backend, config, *, read=read_fingerprint):
    _, expected_key = binding(scope, stack)
    check_backend(backend, expected_key)
    dependencies = dependency_keys(scope, stack, config)
    return {
        "state": read(backend),
        "dependencies": {name: read(dict(backend, key=key)) for name, key in dependencies.items()},
    }


def require_same_snapshot(expected, actual, *, generation=False):
    def comparable(fingerprint):
        values = tuple(fingerprint[key] for key in ("backend", "lineage", "serial", "content_sha256"))
        return values + (fingerprint.get("etag"), fingerprint.get("version_id")) if generation else values

    if (comparable(expected["state"]) != comparable(actual["state"])
            or expected["dependencies"].keys() != actual["dependencies"].keys()
            or any(comparable(prior) != comparable(actual["dependencies"][name])
                   for name, prior in expected["dependencies"].items())):
        raise ValueError("State changed; dispatch a new plan")


def aib_networks(scope, config, *, read=read_fingerprint):
    """Resolve only configured AIB subnet references from verified Network state."""
    images = dict(config.get("compute_gallery", {}).get("images", {}))
    images.update(config.get("image_definitions", {}))
    builders = {name: image for name, image in images.items()
                if image.get("image_builder", {}).get("enabled") is True}
    if not builders:
        return {}
    storage_scope, key = binding(scope, "network")
    if storage_scope != scope:
        raise ValueError("Unexpected Network backend scope")
    global_config = config["global"]
    backend = dict(global_config["state_backend"], subscription_id=global_config["subscription_id"], key=key)
    _, outputs = read(backend, outputs=["networks", "external_runner_spokes"])
    networks, external = outputs["networks"], outputs["external_runner_spokes"]
    if not isinstance(networks, dict) or not isinstance(external, dict):
        raise ValueError("Invalid Network state outputs")
    result = {}
    for name, image in builders.items():
        builder = image["image_builder"]
        parts = builder.get("subnet_ref", "").split(".")
        region = builder.get("location") or config.get("compute_gallery", {}).get("location") or global_config["location"]
        if len(parts) != 4 or parts[0] not in {"hubs", "spokes"} or parts[1] != region or not all(parts):
            raise ValueError("Invalid AIB network reference")
        ref = ".".join(parts[:3])
        entry = networks.get(ref, external.get(ref))
        if not isinstance(entry, dict) or not isinstance(entry.get("subnet_ids"), dict):
            raise ValueError("Missing AIB network output")
        vnet = entry.get("virtual_network_id")
        subnet = entry["subnet_ids"].get(parts[3])
        pattern = r"/subscriptions/" + re.escape(global_config["subscription_id"]) + r"/resourceGroups/[^/]+/providers/Microsoft[.]Network/virtualNetworks/[^/]+"
        if (not isinstance(vnet, str) or not re.fullmatch(pattern, vnet, re.IGNORECASE) or
                not isinstance(subnet, str) or not re.fullmatch(re.escape(vnet) + r"/subnets/[^/]+", subnet, re.IGNORECASE)):
            raise ValueError("Invalid or inconsistent AIB network resource IDs")
        result[name] = {"virtual_network_id": vnet, "subnet_id": subnet}
    return result


if __name__ == "__main__":
    try:
        request = strict_json(sys.stdin.buffer.read())
        print(json.dumps(aib_networks(request["scope"], request["config"])))
    except (ValueError, KeyError, TypeError):
        print("Unable to resolve AIB Network state outputs", file=sys.stderr)
        sys.exit(1)
