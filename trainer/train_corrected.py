"""Use upstream MeanFlow/Trainer; select EMA by held-out target loss, never test WER."""
import argparse
import hashlib
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from safetensors.torch import load_file, save_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime.common import ROOT, MODELS, MEANVC2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--learning-rate", type=float, default=5e-5)
    parser.add_argument("--model", choices=["40ms", "120ms"], default="40ms")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-len", type=int, default=500)
    parser.add_argument("--warmup-steps", type=int, default=50)
    parser.add_argument("--checkpoint-interval", type=int, default=120)
    parser.add_argument("--legacy-speaker-features", action="store_true",
                        help="Negative control: change only training xvectors, retain corrected validation features")
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    os.environ["WANDB_MODE"] = "disabled"
    torch.set_num_threads(1)
    random.seed(666)
    np.random.seed(666)
    torch.manual_seed(666)
    sys.path.insert(0, str(MEANVC2))
    from src.model import DiT, Trainer
    from src.dataset.npy_dataset import NpyDataset
    config_path = MEANVC2 / f"src/config/config_{args.model}_40ms.json"
    model = DiT(**json.loads(config_path.read_text())["model"])
    initial_path = MODELS / f"meanvc2_{args.model}_40ms.safetensors"
    initial = load_file(str(initial_path))
    model.load_state_dict(initial, strict=True)
    assert all(torch.equal(model.state_dict()[k], v) for k, v in initial.items())
    settings = SimpleNamespace(dataset_path=str(args.data.resolve() / "train.list"),
                               feature_list=["bn", "mel", "xvector"], additional_feature_list=["inputs_length"],
                               feature_pad_values=[0., -1., 0.], max_len=args.max_len, batch_size=args.batch_size, num_workers=0,
                               flow_ratio=.75, cfg_ratio=.2, cfg_scale=2., p=.5)
    if args.legacy_speaker_features:
        rows = [line.split("|") for line in Path(settings.dataset_path).read_text().splitlines() if line]
        for row in rows:
            row[3] = str(ROOT / "finetune_data/xvectors" / (row[0] + ".npy"))
        control_list = args.out / "train_legacy_xvectors.list"
        control_list.write_text("\n".join("|".join(row) for row in rows) + "\n")
        settings.dataset_path = str(control_list)
    validation = NpyDataset(str(args.data.resolve() / "validation.list"),
                            settings.feature_list, settings.additional_feature_list, max_len=settings.max_len)
    report = {"settings": vars(settings), "epochs": args.epochs, "learning_rate": args.learning_rate,
              "legacy_training_speaker_features": args.legacy_speaker_features,
              "model": args.model, "seed": 666, "warmup_steps": args.warmup_steps, "checkpoint_interval": args.checkpoint_interval,
              "selection": "Lowest EMA held-out target MSE over 3 fixed RNG seeds; step 0 included. Not test WER.",
              "initial_weights": str(initial_path.relative_to(ROOT)),
              "initial_weights_sha256": hashlib.sha256(initial_path.read_bytes()).hexdigest(),
              "scheduler": "Unmodified upstream: linear warmup then 1000000-step decay",
              "upstream_diff": subprocess.check_output(["git", "-C", str(MEANVC2), "diff"], text=True),
              "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [Path(__file__), config_path, MEANVC2 / "src/model/trainer.py", MEANVC2 / "src/model/cfm_mean_flow.py", MEANVC2 / "src/dataset/npy_dataset.py"]},
              "validation": [], "best_step": None}
    started = time.monotonic()

    class AuditTrainer(Trainer):
        def measure(self, step):
            if any(row["step"] == step for row in report["validation"]):
                return
            np_state, py_state = np.random.get_state(), random.getstate()
            scores = []
            self.ema_model.ema_model.eval()
            # MeanFlow's JVP needs autograd even when evaluating loss.
            with torch.random.fork_rng(devices=[self.accelerator.device]):
                for seed in [101, 202, 303]:
                    torch.manual_seed(seed)
                    np.random.seed(seed)
                    random.seed(seed)
                    for item in validation:
                        batch = validation.custom_collate_fn([item])
                        batch = {k: v.to(self.accelerator.device) for k, v in batch.items()}
                        loss, mse = self.meanflow.loss(self.ema_model.ema_model, x=batch["mel"], bn=batch["bn"],
                                                      spks=batch["xvector"], inputs_length=batch["inputs_length"])
                        scores.append(float(mse.detach()))
                        del loss, mse
            np.random.set_state(np_state)
            random.setstate(py_state)
            score = float(np.mean(scores))
            assert math.isfinite(score)
            path = args.out / f"ema_{step}.safetensors"
            save_file({k: v.detach().cpu().contiguous() for k, v in self.ema_model.ema_model.state_dict().items()}, str(path))
            if step == 0:
                restored = load_file(str(path))
                assert restored.keys() == initial.keys()
                assert all(torch.equal(restored[k], initial[k]) for k in initial)
                report["zero_step_roundtrip"] = {"tensors": len(initial), "bitwise_identical": True}
            if not report["validation"] or score < min(r["mse"] for r in report["validation"]):
                report["best_step"] = step
                shutil.copy2(path, args.out / "selected.safetensors")
            report["validation"].append({"step": step, "mse": score, "seconds": time.monotonic()-started})
            report["peak_cuda_bytes"] = torch.cuda.max_memory_allocated()
            (args.out / "training.json").write_text(json.dumps(report, indent=2))
            print(f"VALIDATION step={step} mse={score:.6f} selected={report['best_step']}", flush=True)

        def save_checkpoint(self, step, last=False):
            if last:
                super().save_checkpoint(step, last=True)
            self.measure(step)

    trainer = AuditTrainer(model, settings, args.epochs, args.learning_rate, num_warmup_updates=args.warmup_steps,
                           save_per_updates=args.checkpoint_interval, last_per_steps=100000,
                           checkpoint_path=str(args.out / "checkpoints"), batch_size=args.batch_size,
                           wandb_run_name=args.out.name)
    original_log = trainer.accelerator.log

    def log(values, step=None, **kwargs):
        assert all(math.isfinite(float(v)) for v in values.values()), values
        with (args.out / "steps.jsonl").open("a") as f:
            f.write(json.dumps({"step": step, **values}) + "\n")
        return original_log(values, step=step, **kwargs)

    trainer.accelerator.log = log
    trainer.measure(0)
    trainer.train(resumable_with_seed=666)
    report["completed"] = True
    report["seconds"] = time.monotonic() - started
    (args.out / "training.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report["validation"], indent=2), flush=True)


if __name__ == "__main__":
    main()
