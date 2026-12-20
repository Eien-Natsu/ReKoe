# 本地训练器

## 前置依赖

- x86-64 Linux（Windows 可用 WSL2）、Git 和 `uv`。
- NVIDIA GPU，以及支持 CUDA 12.8 的 NVIDIA 驱动。
- 同一说话人的清晰录音，总长最多 30 分钟，至少包含 3 分钟可用语音。支持 WAV、MP3、FLAC、M4A、OGG、Opus 和 AAC。
- 训练工作目录所在的磁盘至少有 8 GiB 可用空间。

## 安装训练依赖

在 ReKoe 仓库根目录执行本页命令。使用 WSL2 时，在 WSL2 终端中执行。

```bash
uv sync --project trainer --locked
```

## 准备 MeanVC2 源码

```bash
uv run --project trainer --locked python -m trainer.prepare source
```

## 准备训练和导出所需的模型

先按说明下载训练权重和通用模型。[MeanVC2 预训练权重](../docs/model-setup.md#meanvc2-预训练权重) · [通用模型](../docs/model-setup.md#通用模型)

下载完成后运行以下命令。

```bash
uv run --project trainer --locked python -m trainer.prepare models
```

## 训练并导出音色包

将录音放在同一个目录里。可先运行以下命令检查训练环境和模型。

```bash
uv run --project trainer --locked python trainer/pipeline.py --check
```

替换示例中的录音目录、音色名和工作目录，运行训练命令。

```bash
uv run --project trainer --locked python trainer/pipeline.py \
  --input /private/target-audio --name '我的音色' \
  --work trainer/runtime/my-voice
```

`--work` 使用尚不存在的目录。训练完成后，该目录会生成以音色命名的文件，例如 `我的音色.rekoevoice`。[导入 Android 应用](../docs/android-deployment.md#导入音色包) · [桌面试听](../desktop/README.md)

已有训练结果时，可以接着导出或重新打包。[导出现有训练结果](../docs/voice-packs.md#导出现有训练结果)
