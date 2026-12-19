# 模型准备

本页命令均在 ReKoe 仓库根目录运行。

| 用途 | 需要准备的模型 |
| --- | --- |
| 构建 Android APK | [通用模型](#通用模型)和[输入检测模型](#输入检测模型) |
| 桌面试听 | [通用模型](#通用模型)，启用语音门控时另需[输入检测模型](#输入检测模型) |
| 从录音训练并导出音色包 | [MeanVC2 预训练权重](#meanvc2-预训练权重)和[通用模型](#通用模型) |
| 导出已有训练结果 | [通用模型](#通用模型) |

## 通用模型

用 GitHub CLI 下载 `rekoe-shared-models-v1.tar.gz`。也可以在发布页下载，将文件放到 `mobile/releases/`。[ReKoe v0.7.0 发布页](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)

```bash
gh release download v0.7.0 --repo Eien-Natsu/ReKoe \
  --pattern 'rekoe-shared-models-v1.tar.gz' --dir mobile/releases
```

运行 `sha256sum mobile/releases/rekoe-shared-models-v1.tar.gz`，确认结果与发布记录中该文件的 `sha256` 一致，再在仓库根目录解包。[发布记录](../mobile/release.json)

```bash
tar -xzf mobile/releases/rekoe-shared-models-v1.tar.gz
```

解包后，`asr.onnx`、`vocos.onnx`、`mel_matrix.f32` 和 `manifest.json` 位于 `mobile/app/src/main/assets/shared/`。通用模型清单记录各文件的大小与 SHA-256，供桌面试听、Android 构建检查和音色包导出校验使用。[通用模型清单](../mobile/shared-models.json)

## 输入检测模型

用 Python 3.11 或更新版本运行以下命令。脚本会下载并校验 Silero VAD 模型，将 `silero_vad.onnx` 放到 `mobile/app/src/main/assets/input/`，并准备随 APK 分发的许可文件。[输入检测模型清单](../mobile/input-model.json)

```bash
python3 mobile/tools/prepare_input_model.py
```

## MeanVC2 预训练权重

在仓库根目录创建 `models/`，将下面的文件以原文件名保存到该目录。

| 文件 | 用途 |
| --- | --- |
| [fastu2pp_160ms.pt](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/fastu2pp_160ms.pt) | 提取语音内容特征 |
| [meanvc2_120ms_40ms.safetensors](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/meanvc2_120ms_40ms.safetensors) | 微调的初始权重 |
| [wavlm_large_finetune.pth](https://drive.google.com/file/d/1-aE1NfzpRCLxA4GUxX9ITI3F9LlbtEGP/view) | 提取说话人特征 |

重建通用声码器时，还需下载 `vocos.pt` 到 `models/`。[下载 Vocos 权重](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/vocos.pt)
