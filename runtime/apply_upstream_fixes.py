"""Apply the pinned upstream fbank fix without touching unrelated vendor changes."""
import hashlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BEFORE = "2009e25c606d5a9cf8ebb143c58520ede2cf6b7831412981d780dc32d555e725"
AFTER = "f6b644878a38c548426219742455be3eee1a9d36d14bc2da6982ed24654cf2da"


def main():
    repo = ROOT / "third_party/MeanVC2"
    runtime = repo / "runtime/run_rt.py"
    digest = hashlib.sha256(runtime.read_bytes()).hexdigest()
    if digest == AFTER:
        print("Upstream f8d6aec frontend fix already installed.")
        return
    if digest != BEFORE:
        raise RuntimeError("Unrecognized runtime contents; refusing to overwrite local changes")
    patch = Path(__file__).with_name("patches") / "meanvc2-fbank-alignment.patch"
    subprocess.run(["git", "-C", str(repo), "apply", "--check", str(patch)], check=True)
    subprocess.run(["git", "-C", str(repo), "apply", str(patch)], check=True)
    assert hashlib.sha256(runtime.read_bytes()).hexdigest() == AFTER
    print("Installed upstream f8d6aec frontend fix; runtime exactly matches 13acf84.")


if __name__ == "__main__":
    main()
