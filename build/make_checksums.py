"""Write SHA256SUMS-<platform>.txt next to the artifacts in a directory.

Usage: python build/make_checksums.py <directory> <output-name>
"""
import hashlib
import sys
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    directory = Path(sys.argv[1] if len(sys.argv) > 1 else "dist-artifacts")
    output_name = sys.argv[2] if len(sys.argv) > 2 else "SHA256SUMS.txt"
    directory.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.name != output_name)
    lines = [f"{sha256(p)}  {p.name}" for p in files]
    (directory / output_name).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    print(f"Wrote {len(lines)} checksums to {directory / output_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
