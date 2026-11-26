"""Read Terraform state without taking an Azure Blob lease."""

from datetime import datetime, timezone
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from deployment_contract import binding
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
    """Match the count predicates for the two declared Network data sources."""
    binding(scope, stack)
    if stack == "03-platform-ops":
        settings = _mapping(config["platform_ops"])
        runners = settings.get("github_vmss_runners")
        ai = settings.get("ai", {})
        vms = _mapping(config.get("compute_vms", {}))
        machines = _mapping(vms.get("domain_controllers", {})) | _mapping(vms.get("management_hosts", {}))
        active = (
            (runners is not None and _enabled(runners))
            or (_enabled(settings) and _enabled(ai) and ai.get("private_endpoint_subnet_ref") is not None)
            or any(_enabled(vm) for vm in machines.values())
        )
    elif stack == "04-avd":
        active = False
        for region in (_mapping(config["avd"]).get("hostpools") or {}).values():
            if region is None:
                continue
            for pool in _mapping(region).values():
                if not _enabled(pool):
                    continue
                hosts = _mapping(pool.get("session_hosts", {}))
                count = hosts.get("count", 0)
                if type(count) is not int:
                    raise ValueError("Invalid AVD session host count")
                active |= _enabled(hosts, True) and count > 0 and hosts.get("subnet_ref") is not None
                active |= _enabled(pool.get("fslogix", {}))
    else:
        active = False
    return {"02-network": binding(scope, "02-network")[1]} if active else {}


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def read_fingerprint(backend, *, invoke=subprocess.run):
    """Use Entra-authenticated HEAD and a conditional GET against the exact blob."""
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
            raise ValueError("State blob could not be read")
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
        return fingerprint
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
