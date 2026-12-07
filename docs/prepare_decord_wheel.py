"""Repack only the pinned Linux Decord 0.6.0 artifact for this station's CPython 3.12."""
import argparse
import hashlib
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
from zipfile import ZipFile

UPSTREAM = "51997f20be8958e23b7c4061ba45d0efcd86bffd5fe81c695d0befee0d442976"
INFO = "decord-0.6.0.dist-info/"
OLD = b"Tag: cp36-cp36m-manylinux2010_x86_64"
NEW = b"Tag: cp312-none-manylinux2010_x86_64"
FILENAME = "decord-0.6.0-cp312-none-manylinux2010_x86_64.whl"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if (platform.system(), platform.machine(), sys.version_info[:2]) != ("Linux", "x86_64", (3, 12)):
        parser.error("Use Linux x86_64 with CPython 3.12.")
    if hashlib.sha256(args.upstream.read_bytes()).hexdigest() != UPSTREAM:
        parser.error("Upstream SHA-256 differs from the verified release.")
    args.out.mkdir(parents=True, exist_ok=True)
    if (args.out / FILENAME).exists():
        parser.error("Output wheel already exists. Choose an empty output directory.")
    with ZipFile(args.upstream) as source, tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "decord-0.6.0"
        source.extractall(folder)  # Archive pinned by digest above.
        metadata = folder / INFO / "WHEEL"
        data = metadata.read_bytes()
        if data.count(OLD) != 1:
            raise ValueError("Unexpected upstream wheel tag")
        metadata.write_bytes(data.replace(OLD, NEW))
        subprocess.run([sys.executable, "-m", "wheel", "pack", str(folder), "-d", str(args.out)], check=True)
        with ZipFile(args.out / FILENAME) as packed:
            files = {n for n in source.namelist() if not n.endswith("/")}
            if files != {n for n in packed.namelist() if not n.endswith("/")}:
                raise ValueError("Unexpected file list")
            for name in files - {INFO + "WHEEL", INFO + "RECORD"}:
                if source.read(name) != packed.read(name):
                    raise ValueError(f"Unexpected change in {name}")
    print(f"Verified unchanged package payload: {args.out / FILENAME}")


if __name__ == "__main__":
    main()
