# 模型准备

本页命令均在 ReKoe 仓库根目录运行。

| 用途 | 需要准备的模型 |
| --- | --- |
| 构建 Android APK | [通用模型](#通用模型)，构建命令会准备输入检测模型 |
| 桌面试听 | [通用模型](#通用模型)，启用语音门控时另需[输入检测模型](#输入检测模型) |
| 从录音训练并导出音色包 | [MeanVC2 预训练权重](#meanvc2-预训练权重)和[通用模型](#通用模型) |
| 导出已有训练结果 | [通用模型](#通用模型) |

## 通用模型

下载 `rekoe-shared-models-v1.tar.gz`，放到 `mobile/releases/`。已经安装 GitHub CLI 的读者也可以用下面的命令下载。[ReKoe v0.7.0 发布页](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)

```bash
gh release download v0.7.0 --repo Eien-Natsu/ReKoe \
  --pattern 'rekoe-shared-models-v1.tar.gz' --dir mobile/releases
```

运行 `sha256sum mobile/releases/rekoe-shared-models-v1.tar.gz`，确认结果与发布记录中该文件的 `sha256` 一致，再解包。[发布记录](../mobile/release.json)

```bash
tar -xzf mobile/releases/rekoe-shared-models-v1.tar.gz
```

解包后的模型位于 `mobile/app/src/main/assets/shared/`。

## 输入检测模型

桌面试听需要启用语音门控时，用 Python 3.11 或更新版本运行以下命令下载所需的模型。

```bash
python3 mobile/tools/prepare_input_model.py
```

## MeanVC2 预训练权重

在仓库根目录创建 `models/`，将下面的文件以原文件名保存到该目录。

- [fastu2pp_160ms.pt](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/fastu2pp_160ms.pt)
- [meanvc2_120ms_40ms.safetensors](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/meanvc2_120ms_40ms.safetensors)
- [wavlm_large_finetune.pth](https://drive.google.com/file/d/1-aE1NfzpRCLxA4GUxX9ITI3F9LlbtEGP/view)
