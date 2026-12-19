# 本地训练器

从目标说话人的音频生成应用可导入的音色包。

## 准备

### 安装训练依赖

训练需要 x86-64 Linux 或 Windows 上的 x86-64 WSL2，以及可用的 NVIDIA GPU 和支持 CUDA 12.8 的驱动。使用 WSL2 时，在 WSL2 终端中执行本页命令。

安装 `uv` 后，在 ReKoe 仓库根目录运行以下命令，准备训练所需的 Python 和依赖。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)

```bash
uv sync --project trainer --locked
```

### 准备 MeanVC2 源码

首次部署时，在 ReKoe 仓库根目录运行以下命令，准备训练所需的 MeanVC2 源码。

```bash
git clone https://github.com/ASLP-lab/MeanVC2.git third_party/MeanVC2
git -C third_party/MeanVC2 checkout 0d39c8ae416a37edb9884db67334e4b9d0c3e308
git -C third_party/MeanVC2 apply ../../runtime/patches/meanvc2-runtime-training.patch
```

### 准备训练和导出所需的模型

先按说明下载训练权重和通用模型。[MeanVC2 预训练权重](../docs/model-setup.md#meanvc2-预训练权重) · [通用模型](../docs/model-setup.md#通用模型)

下载完成后，在仓库根目录运行以下命令，完成训练模型的配置。

```bash
mkdir -p third_party/MeanVC2/preprocess/ckpts
test -f third_party/MeanVC2/preprocess/ckpts/fastu2pp_160ms.pt || \
  ln -s ../../../../models/fastu2pp_160ms.pt third_party/MeanVC2/preprocess/ckpts/fastu2pp_160ms.pt

uv run --project trainer --locked python - <<'PY'
import json
from pathlib import Path

import torch

config = json.loads(Path("runtime/wavlm_large_config.json").read_text())
torch.save(config, "models/wavlm_large_cfg.pt")
PY
```

### 准备录音

将同一位说话人的清晰录音放进同一个目录。录音总长最多 30 分钟，其中至少需要 3 分钟可用语音，准备时要给停顿和静音留出余量。支持 WAV、MP3、FLAC、M4A、OGG、Opus 和 AAC。

## 运行

在仓库根目录先运行 `--check` 检查训练环境和模型。

```bash
uv run --project trainer --locked python trainer/pipeline.py --check
```

检查通过后开始训练。把 `--input` 换成录音目录，`--name` 换成应用中显示的音色名。`--work` 指定训练和导出的保存位置，每次训练使用一个尚不存在的目录，所在磁盘至少留出 8 GiB 空间。

```bash
uv run --project trainer --locked python trainer/pipeline.py \
  --input /private/target-audio --name '我的音色' \
  --work trainer/runtime/my-voice
```

训练和导出成功后，在工作目录中找到 `result.voicepack.zip`。在 Android 应用里选择「导入音色包」，也可以拿它在电脑上试听。[桌面试听](../desktop/README.md)

已有训练结果时，可以接着导出或重新打包。[导出现有训练结果](../docs/voice-packs.md#导出现有训练结果)

## 测试

安装训练依赖后，在仓库根目录运行单元测试。

```bash
uv run --project trainer --locked python -m unittest discover -s trainer -p 'test_*.py' -v
```
