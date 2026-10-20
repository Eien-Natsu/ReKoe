"""Stage the pinned input detector and bundled third-party license texts."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Use an existing copy with the exact pinned hash")
    args = parser.parse_args()
    spec_path = ROOT / "mobile/input-model.json"
    spec = json.loads(spec_path.read_text())
    folder = ROOT / "mobile/app/src/main/assets/input"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / spec["file"]
    if not target.exists() or target.stat().st_size != spec["bytes"] or digest(target) != spec["sha256"]:
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".partial", delete=False) as temporary:
            partial = Path(temporary.name)
        try:
            if args.source:
                shutil.copyfile(args.source, partial)
            else:
                with urllib.request.urlopen(spec["url"], timeout=60) as source, partial.open("wb") as out:
                    shutil.copyfileobj(source, out)
            if partial.stat().st_size != spec["bytes"] or digest(partial) != spec["sha256"]:
                raise ValueError("Input detector checksum mismatch")
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    shutil.copyfile(spec_path, folder / "manifest.json")
    shutil.copyfile(ROOT / "licenses/silero-vad.txt", folder / "LICENSE.txt")
    asset_root = folder.parent
    license_folder = asset_root / "licenses"
    license_folder.mkdir(exist_ok=True)
    for source in (ROOT / "licenses").glob("*.txt"):
        shutil.copyfile(source, license_folder / source.name)
    shutil.copyfile(ROOT / "THIRD_PARTY_NOTICES.md", asset_root / "THIRD_PARTY_NOTICES.md")
    print("Input detector ready:", spec["id"])


if __name__ == "__main__":
    main()
