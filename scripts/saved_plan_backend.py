"""Read the backend binding from a Terraform 1.9.5 saved plan."""

from zipfile import BadZipFile, ZipFile

import msgpack

from deployment_contract import TERRAFORM_VERSION
from plan_manifest import strict_json


def _wire_fields(data):
    offset = 0

    def varint():
        nonlocal offset
        value = 0
        for shift in range(0, 64, 7):
            byte = data[offset]
            offset += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("Invalid plan wire integer")

    while offset < len(data):
        tag = varint()
        field, wire = divmod(tag, 8)
        if field == 0:
            raise ValueError("Invalid plan wire field")
        if wire == 0:
            yield field, varint()
        else:
            size = varint() if wire == 2 else {1: 8, 5: 4}[wire]
            end = offset + size
            if end > len(data):
                raise ValueError("Truncated plan wire field")
            yield field, data[offset:end]
            offset = end


def _select(data, required):
    values = {}
    for field, value in _wire_fields(data):
        if field in required:
            if field in values or type(value) is not required[field]:
                raise ValueError("Unexpected plan field")
            values[field] = value
    if values.keys() != required.keys():
        raise ValueError("Missing plan field")
    return values


def verify_saved_backend(plan, expected):
    """Validate exactly the non-null config that Terraform will use to apply."""
    try:
        with ZipFile(plan) as archive:
            if archive.namelist().count("tfplan") != 1 or archive.getinfo("tfplan").file_size > 128 * 1024 * 1024:
                raise ValueError("Invalid saved plan entry")
            fields = _select(archive.read("tfplan"), {1: int, 13: bytes, 14: bytes})
        if fields[1] != 3 or fields[14] != TERRAFORM_VERSION.encode("ascii"):
            raise ValueError("Unsupported Terraform plan format")
        backend = _select(fields[13], {1: bytes, 2: bytes, 3: bytes})
        if backend[1] != b"azurerm" or backend[3] != b"default":
            raise ValueError("Unexpected saved backend or workspace")

        def unique_mapping(pairs):
            result = dict(pairs)
            if len(result) != len(pairs):
                raise ValueError("Duplicate backend field")
            return result

        settings = msgpack.unpackb(_select(backend[2], {1: bytes})[1], object_pairs_hook=unique_mapping)
        actual = {key: value for key, value in settings.items() if value is not None}
        if (actual != dict(expected, use_oidc=True, use_azuread_auth=True)
                or actual.get("use_oidc") is not True or actual.get("use_azuread_auth") is not True):
            raise ValueError("Unexpected saved backend settings")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, BadZipFile) as exc:
        raise ValueError("Saved plan embeds an invalid backend or runtime credential override") from exc


def verify_backend_metadata(raw, expected):
    """Verify Terraform's local CLI backend cache before installing it."""
    metadata = strict_json(raw)
    if (not isinstance(metadata, dict)
            or not {"version", "terraform_version", "backend"} <= metadata.keys()
            or not metadata.keys() <= {"version", "terraform_version", "backend", "serial", "lineage"}
            or metadata["version"] != 3 or metadata["terraform_version"] != TERRAFORM_VERSION):
        raise ValueError("Unsupported local Terraform backend metadata")
    backend = metadata["backend"]
    if (not isinstance(backend, dict) or backend.keys() != {"type", "config", "hash"}
            or backend["type"] != "azurerm" or type(backend["hash"]) is not int
            or not isinstance(backend["config"], dict)):
        raise ValueError("Invalid local Terraform backend metadata")
    config = {key: value for key, value in backend["config"].items() if value is not None}
    if (config != dict(expected, use_oidc=True, use_azuread_auth=True)
            or config.get("use_oidc") is not True or config.get("use_azuread_auth") is not True):
        raise ValueError("Local backend metadata has unexpected settings or credentials")
