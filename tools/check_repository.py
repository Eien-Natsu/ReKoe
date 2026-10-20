"""Check ReKoe source hygiene and the exact shared-model package boundary."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("models/", "assets/", "finetune_data/", "reference/", "third_party/",
           "spike/traces/", "spike/onnx/", "mobile/traces/", "mobile/releases/",
           "mobile/baseline/", "mobile/app/src/main/assets/", "trainer/runtime/",
           
           ".venv", "mobile/.tools/", "mobile/.gradle/",
           "mobile/build/", "mobile/app/build/", "mobile/app/.cxx/", "input_audio/runtime/")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(assets=False, apk=None):
    errors = []
    files = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT).decode().split("\0")
    checked = 0
    for name in sorted(set(filter(None, files))):
        path = ROOT / name
        if not path.is_file():
            continue
        if name.startswith(PRIVATE) or name.endswith((".apk", ".onnx", ".safetensors", ".jks", ".keystore", ".wav")):
            errors.append(f"Private/generated file tracked: {name}")
        if path.stat().st_size > 2 * 1024 * 1024:
            errors.append(f"Source exceeds size limit: {name}")
        try:
            if path.suffix == ".py":
                ast.parse(path.read_text(), filename=name)
            elif path.suffix == ".json":
                json.loads(path.read_text())
        except (ValueError, SyntaxError) as error:
            errors.append(f"Invalid source: {name}: {error}")
        checked += 1
    manifest = json.loads((ROOT / "mobile/shared-models.json").read_text())
    expected = manifest["assets"]
    if set(expected) != {"asr.onnx", "vocos.onnx", "mel_matrix.f32"}:
        errors.append("Shared manifest contains unexpected models")
    if assets:
        folder = ROOT / "mobile/app/src/main/assets"
        names = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        if names != {"shared/manifest.json", *["shared/" + n for n in expected]}:
            errors.append("APK assets must contain only the shared manifest and three shared components")
        for name, spec in expected.items():
            path = folder / "shared" / name
            if not path.is_file() or path.stat().st_size != spec["bytes"] or digest(path) != spec["sha256"]:
                errors.append(f"Missing or mismatched shared asset: {name}")
        try:
            if json.loads((folder / "shared/manifest.json").read_text()) != manifest:
                errors.append("Packaged shared manifest differs from source")
        except (OSError, ValueError):
            errors.append("Shared manifest is missing or invalid")
    if apk:
        with zipfile.ZipFile(apk) as archive:
            names = {n for n in archive.namelist() if n.startswith("assets/") and not n.endswith("/")}
            if names != {"assets/shared/manifest.json", *["assets/shared/" + n for n in expected]}:
                errors.append("APK contains unexpected assets")
            for name, spec in expected.items():
                with archive.open("assets/shared/" + name) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != spec["sha256"]:
                        errors.append(f"APK shared asset mismatch: {name}")
            if json.loads(archive.read("assets/shared/manifest.json")) != manifest:
                errors.append("APK shared manifest mismatch")
    print(f"Checked {checked} source files; shared assets={assets}, APK={bool(apk)}")
    for error in errors:
        print(error)
    return not errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", action="store_true")
    parser.add_argument("--apk", type=Path)
    args = parser.parse_args()
    raise SystemExit(0 if check(args.assets, args.apk) else 1)
