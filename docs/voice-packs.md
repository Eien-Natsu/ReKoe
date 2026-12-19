# 导出音色包

已有训练结果时，可以将它导出为 Android 应用和桌面试听可用的 `.voicepack.zip`。只有录音时，先训练音色。[本地训练器](../trainer/README.md)

## 导出现有训练结果

在这台电脑上首次导出时，先按说明准备 Python 依赖、MeanVC2 源码和通用模型。[安装训练依赖](../trainer/README.md#安装训练依赖) · [准备 MeanVC2 源码](../trainer/README.md#准备-meanvc2-源码) · [通用模型](model-setup.md#通用模型)

### 接着完成导出

如果训练已完成且工作目录里还没有 `pack/`，在仓库根目录运行以下命令。把 `--work` 换成原训练工作目录，导出的 `result.voicepack.zip` 会保存在那里。

```bash
uv run --project trainer --locked python trainer/pipeline.py --work trainer/runtime/my-voice --export-only
```

### 导出到新目录

想保留已有的导出结果，或手头只有训练权重和注册文件时，用新目录导出。使用同一次训练生成的 `training/selected.safetensors` 和 `registration.npy`。`--step` 填入 `training/training.json` 的 `best_step`，`--name` 填入应用中显示的音色名。每次导出使用一个尚不存在的 `--work` 目录。

在仓库根目录运行以下命令，将示例路径和步数替换成实际值。

```bash
uv run --project trainer --locked python mobile/tools/export_voicepack.py \
  --checkpoint trainer/runtime/my-voice/training/selected.safetensors \
  --registration trainer/runtime/my-voice/registration.npy --step 1000 \
  --name '我的音色' --work mobile/traces/custom-export
```

导出完成后，在 `--work` 指定的目录中找到 `result.voicepack.zip`，即可导入应用。

## 音色包兼容性

导出音色包时使用的通用模型需要与播放端的通用模型匹配。模型版本及校验值可以在清单中查到。[通用模型清单](../mobile/shared-models.json)
