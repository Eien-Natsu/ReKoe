# 导出音色包

## 前置依赖

- x86-64 Linux（Windows 可用 WSL2）、Git 和 `uv`。
- 训练器的 Python 环境、MeanVC2 源码，以及与运行端匹配的通用模型。[安装训练依赖](../trainer/README.md#安装训练依赖) · [准备 MeanVC2 源码](../trainer/README.md#准备-meanvc2-源码) · [通用模型](model-setup.md#通用模型)
- 已完成训练的工作目录，或同一次训练生成的权重、注册文件和选中的步数。[本地训练器](../trainer/README.md)

## 导出现有训练结果

在 ReKoe 仓库根目录选择一种方式执行。

### 接着完成导出

训练已完成但尚未开始打包时，把示例路径换成原训练工作目录。

```bash
uv run --project trainer --locked python trainer/pipeline.py --work trainer/runtime/my-voice --export-only
```

### 导出到新目录

要保留已有的导出结果，或只有训练权重和注册文件时，替换下面的路径、音色名和步数后运行。

```bash
uv run --project trainer --locked python mobile/tools/export_voicepack.py \
  --checkpoint trainer/runtime/my-voice/training/selected.safetensors \
  --registration trainer/runtime/my-voice/registration.npy --step 1000 \
  --name '我的音色' --work mobile/traces/custom-export
```

`--checkpoint` 和 `--registration` 使用同一次训练的文件。`--step` 对应 `training/training.json` 中的 `best_step`，`--work` 使用尚不存在的目录。

两种方式都会在 `--work` 目录中生成以音色命名的 `.rekoevoice` 文件，例如 `我的音色.rekoevoice`。导出时会替换文件名中的路径分隔符等不兼容字符，并在 `result.json` 的 `filename` 字段中记录实际文件名。[导入 Android 应用](android-deployment.md#导入音色包) · [桌面试听](../desktop/README.md)
