"""Aggregate only explicit human labels; never infer speech from non-breath."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import soundfile as sf

from .core import RATE, annotation_masks


def summarize(folder, provenance_kind=None):
    report = json.loads((folder / "report.json").read_text())
    if not report["completed"]:
        raise ValueError("Evaluation is incomplete")
    cases = [c for c in report["recordings"] if provenance_kind is None or c["provenance"].get("kind") == provenance_kind]
    if not cases:
        raise ValueError("No recordings match the selected provenance")
    totals = {}
    for case in cases:
        wave, rate = sf.read(folder / case["id"] / "input.wav", dtype="float64")
        assert rate == RATE
        masks = annotation_masks(case["segments"], len(wave))
        for mode, result in case["results"].items():
            counts = totals.setdefault(mode, {"compute_s": 0., "audio_s": 0., "labels": {}})
            counts["compute_s"] += result["processing_seconds"]
            counts["audio_s"] += case["seconds"]
            gain = np.load(folder / case["id"] / mode / "gain.npy", allow_pickle=False)
            for name, mask in masks.items():
                if not mask.any():
                    continue
                label = counts["labels"].setdefault(name, {"samples": 0, "passed": 0, "input_energy": 0., "output_energy": 0.})
                label["samples"] += int(mask.sum())
                label["passed"] += int(np.sum(gain[mask] > .5))
                label["input_energy"] += float(np.sum(wave[mask]**2))
                label["output_energy"] += float(np.sum((wave[mask]*gain[mask])**2))
    results = {}
    for mode, counts in totals.items():
        labels = {}
        for name in ["speech", "breath", "other"]:
            value = counts["labels"].get(name)
            if value is None:
                labels[name] = None
                continue
            ratio = value["output_energy"]/value["input_energy"] if value["input_energy"] > 1e-20 else None
            labels[name] = {"seconds": value["samples"]/RATE, "passed_fraction": value["passed"]/value["samples"],
                            "output_to_input_energy": ratio, "attenuation_db": -10*math.log10(max(ratio, 1e-12)) if ratio is not None else None}
        results[mode] = {"replay_rtf": counts["compute_s"]/counts["audio_s"], "labels": labels}
    return {"recordings": len(cases), "seconds": sum(c["seconds"] for c in cases), "provenance_kind": provenance_kind,
            "results": results, "interpretation": "passed_fraction counts gain > 0.5 inside human-labeled intervals. Missing speech labels prevent conclusions about speech preservation. No Kig recordings in the public test subset."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--kind", default="annotated_public_test_subset")
    args = parser.parse_args()
    summary = summarize(args.folder, args.kind)
    (args.folder / "summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary, indent=2))
