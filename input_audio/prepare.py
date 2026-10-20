"""Prepare private replay fixtures from pinned public sources or local WAVs."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import tarfile

from .detectors import RESPIRO_COMMIT, sha

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "third_party/Respiro-en"
TEST_URL = "https://www.openslr.org/resources/141/test_clean.tar.gz"


def prepare_source():
    if not SOURCE.exists():
        subprocess.run(["git", "clone", "https://github.com/ydqmkkx/Respiro-en.git", str(SOURCE)], check=True)
    subprocess.run(["git", "-C", str(SOURCE), "checkout", "--detach", RESPIRO_COMMIT], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "input_audio/runtime/materials")
    parser.add_argument("--local", type=Path, nargs="*", default=[])
    parser.add_argument("--public-breath-test", action="store_true", help="Stream the 1.2 GB LibriTTS-R test archive until selected files are found")
    parser.add_argument("--archive", type=Path, help="Use an existing LibriTTS-R test_clean archive instead of network")
    args = parser.parse_args()
    prepare_source()
    args.out.mkdir(parents=True, exist_ok=False)
    audio = args.out / "audio"
    audio.mkdir()
    rows = []
    for index, path in enumerate(sorted((SOURCE / "samples").glob("*.wav"))):
        target = audio / f"example_{index:02d}.wav"
        shutil.copy2(path, target)
        rows.append({"id": target.stem, "audio": str(target.relative_to(args.out)), "sha256": sha(target), "segments": [],
                     "provenance": {"kind": "upstream_demo_not_heldout", "source": path.name, "commit": RESPIRO_COMMIT},
                     "annotation_scope": "None; listening only, not a quantitative accuracy test"})
    for index, source in enumerate(args.local):
        target = audio / f"local_{index:02d}.wav"
        shutil.copy2(source, target)
        rows.append({"id": target.stem, "audio": str(target.relative_to(args.out)), "sha256": sha(target), "segments": [],
                     "provenance": {"kind": "private_local", "source": str(source.resolve())}, "annotation_scope": "Unannotated"})
    if args.public_breath_test or args.archive:
        annotations = list(csv.DictReader((SOURCE / "datasets/test-clean.csv").open()))
        selected = [r for r in annotations if json.loads(r["breath"])][:12]
        selected += [r for r in annotations if not json.loads(r["breath"])][:12]
        wanted = {r["path"] + ".wav": r for r in selected}
        found = {}
        if args.archive:
            stream = args.archive.open("rb")
            response = None
        else:
            import requests
            response = requests.get(TEST_URL, stream=True, timeout=(20, 60))
            response.raise_for_status()
            stream = response.raw
        try:
            with tarfile.open(fileobj=stream, mode="r|gz") as archive:
                for member in archive:
                    name = Path(member.name).name
                    if name not in wanted or not member.isfile():
                        continue
                    if member.size > 20*1024*1024:
                        raise ValueError("Unexpected corpus WAV size")
                    target = audio / name
                    with archive.extractfile(member) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)
                    found[name] = target
                    print(f"Collected annotated test WAV {len(found)}/{len(wanted)}", flush=True)
                    if len(found) == len(wanted):
                        break
        finally:
            stream.close()
            if response is not None:
                response.close()
        if set(found) != set(wanted):
            raise ValueError("Archive did not contain all selected recordings")
        for name, annotation in wanted.items():
            target = found[name]
            rows.append({"id": target.stem, "audio": str(target.relative_to(args.out)), "sha256": sha(target),
                         "segments": [{"start": a, "end": b, "label": "breath"} for a, b in json.loads(annotation["breath"])],
                         "annotation_scope": "Exhaustive breath intervals ONLY; remaining audio is unknown, not speech ground truth",
                         "provenance": {"kind": "annotated_public_test_subset", "source": TEST_URL, "license": "CC BY 4.0",
                                        "annotations_commit": RESPIRO_COMMIT,
                                        "annotations_sha256": sha(SOURCE / "datasets/test-clean.csv"),
                                        "selection": "First 12 breath-positive and 12 breath-negative rows; not representative of all speakers or Kig"}})
    (args.out / "manifest.json").write_text(json.dumps({"schema_version": 1, "recordings": rows}, indent=2) + "\n")
    print(args.out / "manifest.json", flush=True)


if __name__ == "__main__":
    main()
