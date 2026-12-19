# 模型准备

## 前置依赖

- ReKoe 仓库和网络连接。
- 解包通用模型需要 `tar`。命令行下载需要 `gh`，手动校验需要 `sha256sum`。
- 准备输入检测模型需要 Python 3.11 或更新版本。

在 ReKoe 仓库根目录执行本页命令，按用途选择需要准备的模型。

| 用途 | 需要准备的模型 |
| --- | --- |
| 构建 Android APK | [通用模型](#通用模型)，构建命令会准备输入检测模型 |
| 桌面试听 | [通用模型](#通用模型)，启用语音门控时另需[输入检测模型](#输入检测模型) |
| 从录音训练并导出音色包 | [MeanVC2 预训练权重](#meanvc2-预训练权重)和[通用模型](#通用模型) |
| 导出已有训练结果 | [通用模型](#通用模型) |

## 通用模型

```bash
gh release download v0.7.0 --repo Eien-Natsu/ReKoe \
  --pattern 'rekoe-shared-models-v1.tar.gz' --dir mobile/releases --skip-existing
```

也可以从发布页下载 `rekoe-shared-models-v1.tar.gz`，保存到 `mobile/releases/`。[ReKoe v0.7.0 发布页](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)

解包前可运行以下命令校验下载文件。

```bash
sha256sum mobile/releases/rekoe-shared-models-v1.tar.gz
```

将输出与发布记录里该附件的 `sha256` 比对。[发布记录](../mobile/release.json)

解包通用模型。

```bash
tar -xzf mobile/releases/rekoe-shared-models-v1.tar.gz
```

解包后的模型位于 `mobile/app/src/main/assets/shared/`。

## 输入检测模型

```bash
python3 mobile/tools/prepare_input_model.py
```

## MeanVC2 预训练权重

```bash
mkdir -p models
```

将下面的文件以原文件名保存到 `models/`。

- [fastu2pp_160ms.pt](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/fastu2pp_160ms.pt)
- [meanvc2_120ms_40ms.safetensors](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/meanvc2_120ms_40ms.safetensors)
- [wavlm_large_finetune.pth](https://drive.google.com/file/d/1-aE1NfzpRCLxA4GUxX9ITI3F9LlbtEGP/view)
