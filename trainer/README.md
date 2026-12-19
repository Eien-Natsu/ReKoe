# 本地训练器

从目标说话人的音频生成应用可导入的音色包。

## 准备

### 安装训练依赖

训练环境使用 x86-64 Linux（包括 WSL2）和支持 CUDA 12.8 的 NVIDIA 驱动。安装 `uv` 后，在仓库根目录运行以下命令。`uv` 会为 `trainer/.venv` 选用 Python 3.11，并按 `trainer/uv.lock` 安装 CUDA 版 PyTorch、MeanVC2 训练依赖和 ONNX 导出依赖。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)

```bash
uv sync --project trainer --locked
```

### 准备 MeanVC2 源码

MeanVC2 提供训练器用来提取语音特征和微调变声模型的代码。首次在此仓库准备训练时，在仓库根目录检出配套版本并应用补丁。[上游版本与补丁记录](../runtime/upstream.lock.json)

```bash
git clone https://github.com/ASLP-lab/MeanVC2.git third_party/MeanVC2
git -C third_party/MeanVC2 checkout 0d39c8ae416a37edb9884db67334e4b9d0c3e308
git -C third_party/MeanVC2 apply ../../runtime/patches/meanvc2-runtime-training.patch
```

### 准备训练和导出所需的模型

下载 MeanVC2 预训练权重到 `models/`，再解包导出音色包时要校验的通用模型。[MeanVC2 预训练权重](../docs/model-setup.md#meanvc2-预训练权重) · [通用模型](../docs/model-setup.md#通用模型)

MeanVC2 的特征提取脚本也会从 `third_party/MeanVC2/preprocess/ckpts/` 读取 `fastu2pp_160ms.pt`。如果该目录还没有这份权重或指向它的链接，在仓库根目录运行以下命令。

```bash
mkdir -p third_party/MeanVC2/preprocess/ckpts
ln -s ../../../../models/fastu2pp_160ms.pt third_party/MeanVC2/preprocess/ckpts/fastu2pp_160ms.pt
```

在仓库根目录用训练环境里的 PyTorch 生成说话人特征提取所需的 `models/wavlm_large_cfg.pt`。[WavLM 配置](../runtime/wavlm_large_config.json)

```bash
uv run --project trainer --locked python - <<'PY'
import json
from pathlib import Path

import torch

config = json.loads(Path("runtime/wavlm_large_config.json").read_text())
torch.save(config, "models/wavlm_large_cfg.pt")
PY
```

### 准备录音

准备 3–30 分钟干净的单人语音，将音频文件放入同一个输入目录。

## 运行

在仓库根目录先运行 `--check` 检查 GPU、训练权重和通用模型。检查通过后开始训练，每次使用新的工作目录。

```bash
uv run --project trainer --locked python trainer/pipeline.py --check
uv run --project trainer --locked python trainer/pipeline.py \
  --input /private/target-audio --name '我的音色' \
  --work trainer/runtime/my-voice
```

完成后导入 `trainer/runtime/my-voice/result.voicepack.zip`。

如果训练已经完成，工作目录里也还没有 `pack/`，可以接着导出。

```bash
uv run --project trainer --locked python trainer/pipeline.py --work trainer/runtime/my-voice --export-only
```

工作目录中已有 `pack/` 时，可以用选出的权重和注册数据在新目录中再次导出。[导出现有训练结果](../docs/voice-packs.md#导出现有训练结果)

## 测试

```bash
uv run --project trainer --locked python -m unittest discover -s trainer -p 'test_*.py' -v
```
