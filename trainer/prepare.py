"""Prepare the pinned MeanVC2 source or configure the downloaded training models."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def prepare_checkout(checkout: Path, revision: str, patch: Path) -> None:
    def git(*args, **kwargs):
        return subprocess.run(["git", "-C", str(checkout), *args], text=True, **kwargs)

    head = git("rev-parse", "HEAD", check=True, capture_output=True).stdout.strip()
    if head != revision:
        changes = git("status", "--porcelain", "--untracked-files=no", check=True, capture_output=True)
        if changes.stdout:
            raise RuntimeError(f"{checkout} 有本地改动，无法切换到训练所需的版本。")
        git("checkout", "--detach", revision, check=True)

    applied = git("apply", "--reverse", "--check", str(patch), capture_output=True)
    if applied.returncode:
        git("apply", str(patch), check=True)


def prepare_source() -> None:
    upstream = json.loads((ROOT / "runtime/upstream.lock.json").read_text())["MeanVC2"]
    checkout = ROOT / "third_party/MeanVC2"
    patch = ROOT / upstream["patch"]
    if not checkout.exists():
        checkout.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=checkout.parent) as directory:
            staged = Path(directory) / checkout.name
            subprocess.run(["git", "clone", upstream["url"], str(staged)], check=True)
            prepare_checkout(staged, upstream["base_commit"], patch)
            staged.rename(checkout)
        return

    if not (checkout / ".git").exists():
        raise RuntimeError(f"{checkout} 已存在，但不是 MeanVC2 的 Git 工作目录。")
    prepare_checkout(checkout, upstream["base_commit"], patch)


def prepare_models() -> None:
    import torch

    checkout = ROOT / "third_party/MeanVC2"
    if not (checkout / ".git").exists():
        raise RuntimeError("请先准备 MeanVC2 源码。")

    models = ROOT / "models"
    weight = models / "fastu2pp_160ms.pt"
    if not weight.is_file():
        raise FileNotFoundError(f"请先下载训练权重到 {weight}")

    target = checkout / "preprocess/ckpts" / weight.name
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        relative_weight = os.path.relpath(weight, target.parent)
        if target.is_symlink():
            with TemporaryDirectory(dir=target.parent) as directory:
                staged = Path(directory) / target.name
                staged.symlink_to(relative_weight)
                staged.replace(target)
        else:
            target.symlink_to(relative_weight)

    config = json.loads((ROOT / "runtime/wavlm_large_config.json").read_text())
    destination = models / "wavlm_large_cfg.pt"
    with TemporaryDirectory(dir=models) as directory:
        staged = Path(directory) / destination.name
        torch.save(config, staged)
        if not destination.is_file() or destination.read_bytes() != staged.read_bytes():
            staged.replace(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("source", "models"))
    args = parser.parse_args()
    try:
        lock = ROOT / "third_party/.rekoe-meanvc2.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            if args.step == "source":
                prepare_source()
                print("MeanVC2 源码已就绪。")
            else:
                prepare_models()
                print("训练模型配置已就绪。")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"准备失败：{error}\n")


if __name__ == "__main__":
    main()
