"""Export a user-supplied target checkpoint and registration to a voice pack."""
import argparse
from pathlib import Path
import shutil
import sys
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from trainer.pipeline import export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--registration", type=Path, required=True, help="Raw float32 speaker embedding .npy, shape [1,256]")
    parser.add_argument("--name", required=True)
    parser.add_argument("--step", type=int, required=True)
    parser.add_argument("--work", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    if not args.name.strip() or len(args.name.encode("utf-16-le")) // 2 > 64 or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in args.name):
        parser.error("Name must contain 1-64 UTF-16 code units without control characters")
    if args.step <= 0:
        parser.error("--step must identify the selected fine-tuning step")
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    (work / "training").mkdir()
    shutil.copy2(args.checkpoint, work / "training/selected.safetensors")
    shutil.copy2(args.registration, work / "registration.npy")
    export(work, {"id": str(uuid.uuid4()), "name": args.name}, {"best_step": args.step})
    print(work / "result.voicepack.zip")


if __name__ == "__main__":
    main()
