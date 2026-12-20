"""Check source hygiene and the exact APK asset boundary."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ("private/", "models/", "assets/", "finetune_data/", "reference/", "third_party/",
           "runtime/traces/", "runtime/onnx/", "spike/traces/", "spike/onnx/", "mobile/traces/", "mobile/releases/",
           "mobile/baseline/", "mobile/app/src/main/assets/", "trainer/runtime/",
           ".venv", "mobile/.tools/", "mobile/.gradle/",
           "mobile/build/", "mobile/app/build/", "mobile/app/.cxx/", "tools/traces/")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check(assets=False, apk=None, builtin_voices=False):
    errors = []
    files = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT).decode().split("\0")
    checked = 0
    for name in sorted(set(filter(None, files))):
        path = ROOT / name
        if not path.is_file():
            continue
        if name.startswith(PRIVATE) or name.endswith((".apk", ".onnx", ".safetensors", ".rekoevoice", ".jks", ".keystore", ".wav")):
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
    input_manifest = json.loads((ROOT / "mobile/input-model.json").read_text())
    if input_manifest["file"] != "silero_vad.onnx":
        errors.append("Input manifest contains an unexpected model")
    packaged = {"shared/" + name: spec for name, spec in expected.items()}
    packaged["input/silero_vad.onnx"] = input_manifest
    metadata = {"shared/manifest.json": manifest, "input/manifest.json": input_manifest}
    licenses = {"input/LICENSE.txt": ROOT / "licenses/silero-vad.txt",
                "THIRD_PARTY_NOTICES.md": ROOT / "THIRD_PARTY_NOTICES.md"}
    licenses.update({"licenses/" + path.name: path for path in (ROOT / "licenses").glob("*.txt")})
    asset_names = {*packaged, *metadata, *licenses}
    if assets:
        folder = ROOT / "mobile/app/src/main/assets"
        names = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        if names != asset_names:
            errors.append("APK assets differ from the shared components, input detector and third-party licenses")
        for name, spec in packaged.items():
            path = folder / name
            if not path.is_file() or path.stat().st_size != spec["bytes"] or digest(path) != spec["sha256"]:
                errors.append(f"Missing or mismatched shared asset: {name}")
        for name, spec in metadata.items():
            try:
                if json.loads((folder / name).read_text()) != spec:
                    errors.append(f"Packaged manifest differs from source: {name}")
            except (OSError, ValueError):
                errors.append(f"Manifest missing or invalid: {name}")
        for name, source in licenses.items():
            target = folder / name
            if not target.is_file() or digest(target) != digest(source):
                errors.append(f"License or notice missing or mismatched: {name}")
    if builtin_voices:
        builtin = json.loads((ROOT / "mobile/builtin-voices.json").read_text(encoding="utf-8"))
        voices = {f"builtin-voices/{voice['id']}.rekoevoice": voice for voice in builtin["voices"]}
        index = "builtin-voices/manifest.json"
        if not voices or len(voices) != len(builtin["voices"]):
            errors.append("Release built-in voice IDs must be present and distinct")
        if assets:
            root = ROOT / "mobile/.tools/builtin-voice-assets"
            names = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
            if names != {*voices, index}:
                errors.append("Built-in voice assets differ from the release manifest")
            for name, spec in voices.items():
                path = root / name
                if not path.is_file() or path.stat().st_size != spec["bytes"] or digest(path) != spec["sha256"]:
                    errors.append(f"Missing or mismatched built-in voice: {name}")
                    continue
                with zipfile.ZipFile(path) as archive:
                    pack = json.loads(archive.read("manifest.json"))
                    if any(pack[key] != spec[key] for key in ("id", "name")):
                        errors.append(f"Built-in voice metadata mismatch: {name}")
            try:
                if json.loads((root / index).read_text(encoding="utf-8")) != builtin:
                    errors.append("Packaged built-in voice manifest differs from source")
            except (OSError, ValueError):
                errors.append("Packaged built-in voice manifest missing or invalid")
        asset_names.update(voices)
        asset_names.add(index)
        packaged.update(voices)
        metadata[index] = builtin
    if apk:
        with zipfile.ZipFile(apk) as archive:
            names = {n for n in archive.namelist() if n.startswith("assets/") and not n.endswith("/")}
            if names != {"assets/" + name for name in asset_names}:
                errors.append("APK contains unexpected assets")
            for name, spec in packaged.items():
                entry = "assets/" + name
                if entry in names:
                    with archive.open(entry) as stream:
                        if archive.getinfo(entry).file_size != spec["bytes"] or hashlib.file_digest(stream, "sha256").hexdigest() != spec["sha256"]:
                            errors.append(f"APK model asset mismatch: {name}")
            for name, spec in metadata.items():
                if "assets/" + name in names and json.loads(archive.read("assets/" + name)) != spec:
                    errors.append(f"APK manifest mismatch: {name}")
            for name, source in licenses.items():
                if "assets/" + name in names and archive.read("assets/" + name) != source.read_bytes():
                    errors.append(f"APK license or notice mismatch: {name}")
    print(f"Checked {checked} source files; assets={assets}, built-in voices={builtin_voices}, APK={bool(apk)}")
    for error in errors:
        print(error)
    return not errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", action="store_true")
    parser.add_argument("--apk", type=Path)
    parser.add_argument("--builtin-voices", action="store_true", help="Require the pinned release voice packs")
    args = parser.parse_args()
    raise SystemExit(0 if check(args.assets, args.apk, args.builtin_voices) else 1)
