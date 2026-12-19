# 本地训练器

从目标说话人的音频生成应用可导入的音色包。

## 准备

### 安装训练依赖

训练环境使用 x86-64 Linux（包括 WSL2）和支持 CUDA 12.8 的 NVIDIA 驱动。安装 `uv` 后，在仓库根目录运行以下命令。`uv` 会为 `trainer/.venv` 选用 Python 3.11，并按 `trainer/uv.lock` 安装 CUDA 版 PyTorch、MeanVC2 训练依赖和 ONNX 导出依赖。[uv 安装说明](https://docs.astral.sh/uv/getting-started/installation/)

```bash
uv sync --project trainer --locked
```

### 准备源码、模型和录音

按说明准备 MeanVC2 源码、预训练权重和 Android 通用模型。[模型准备步骤](../runtime/README.md)
准备 3–30 分钟干净的单人语音，将音频文件放入同一个输入目录。

## 运行

在仓库根目录执行，每次训练使用新的工作目录：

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
