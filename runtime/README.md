# 音色包训练环境

本地训练器用目标说话人的录音训练自定义音色，生成 Android 应用和桌面试听可用的 `.voicepack.zip`。先安装训练依赖，再按本页准备源码和模型文件。[安装训练依赖](../trainer/README.md#安装训练依赖)

已有兼容音色包时，可以直接安装发布版 APK 并导入，或在电脑上启动试听服务。[安装 Android 应用](../README.md#开始使用) · [桌面试听](../desktop/README.md)

要从源码编译 APK，请按 Android 构建步骤准备工具和通用模型。[从源码构建 Android 应用](../mobile/README.md#构建)

## 准备 MeanVC2 源码

MeanVC2 是本地训练器用来提取语音特征和微调变声模型的上游项目。在 ReKoe 仓库根目录执行以下命令，检出与训练器配套的版本并应用补丁。[上游提交和补丁记录](upstream.lock.json)

```bash
git clone https://github.com/ASLP-lab/MeanVC2.git third_party/MeanVC2
git -C third_party/MeanVC2 checkout 0d39c8ae416a37edb9884db67334e4b9d0c3e308
git -C third_party/MeanVC2 apply ../../runtime/patches/meanvc2-runtime-training.patch
```

## 准备模型

按 MeanVC2 的下载说明获取 `fastu2pp_160ms.pt`、`meanvc2_120ms_40ms.safetensors`、`vocos.pt` 和 `wavlm_large_finetune.pth`，放到 ReKoe 的 `models/` 目录。[MeanVC2 权重下载说明](https://github.com/ASLP-lab/MeanVC2/blob/0d39c8ae416a37edb9884db67334e4b9d0c3e308/README.md#2-download-pretrained-models)

MeanVC2 的特征提取脚本还会从 `third_party/MeanVC2/preprocess/ckpts/` 读取 `fastu2pp_160ms.pt`。如果该目录已经有下载好的权重，可以直接复制一份到 ReKoe 的 `models/` 目录。如果权重只在 `models/` 中，在仓库根目录创建链接。

```bash
mkdir -p third_party/MeanVC2/preprocess/ckpts
ln -s ../../../../models/fastu2pp_160ms.pt third_party/MeanVC2/preprocess/ckpts/fastu2pp_160ms.pt
```

提取目标音色时，训练器读取 `models/wavlm_large_cfg.pt`。首次准备权重时，在仓库根目录运行以下命令，从项目校正过的 WavLM 配置生成该文件。[配置记录](wavlm_large_config.json)

```bash
uv run --project trainer --locked python - <<'PY'
import json
from pathlib import Path

import torch

config = json.loads(Path("runtime/wavlm_large_config.json").read_text())
torch.save(config, "models/wavlm_large_cfg.pt")
PY
```

导出音色包时，训练器会校验已发布的 Android 通用模型，包括声码器 `vocos.onnx`。按 Android 构建说明开头的命令下载并解压 `rekoe-shared-models-v1.tar.gz`。[通用模型下载步骤](../mobile/README.md#构建)

## 重建声码器或运行对比评估

重新导出通用声码器 `vocos.onnx` 时需要 MeanVC 提供的 Vocos 源码。微调对比评估脚本使用 MeanVC 仓库中的示例音频。执行这两项操作时，按版本记录将 MeanVC 检出到 `third_party/MeanVC/`。[评估脚本](../trainer/eval_finetune.py) · [上游版本记录](upstream.lock.json)

## 适配测试

```bash
uv run --project trainer --locked python -m unittest discover -s runtime -p 'test_*.py' -v
```
