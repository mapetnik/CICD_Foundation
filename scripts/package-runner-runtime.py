"""Build the reproducible source archive submitted to Flex OneDeploy."""

from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

SIGNER_BUNDLE = "azure-imds-signers.pem"


def package(source: Path, destination: Path, signer_bundle: bytes | None = None) -> str:
    names = {"host.json", "requirements.txt"}
    names.update(p.name for p in source.glob("*.py") if not p.name.startswith("test_"))
    if "function_app.py" not in names:
        raise ValueError("Missing Azure Functions entry point")
    contents = {}
    if signer_bundle is not None:
        contents[SIGNER_BUNDLE] = signer_bundle
    with ZipFile(destination, "w") as archive:
        for name in sorted(names):
            member = source / name
            if not member.is_file() or member.is_symlink():
                raise ValueError(f"Invalid runtime member: {name}")
            contents[name] = member.read_bytes().replace(b"\r\n", b"\n")
        for name, content in sorted(contents.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)
    return sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    print(package(Path(sys.argv[1]), Path(sys.argv[2])))
