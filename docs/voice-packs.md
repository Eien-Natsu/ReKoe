# 音色包生成

从音频素材生成音色包，使用 [本地训练器](../trainer/README.md)。

## 导出现有训练结果

安装训练依赖，检出并修补 MeanVC2 源码，再下载通用模型。导出时使用训练选出的权重及对应的注册 embedding。[安装训练依赖](../trainer/README.md#安装训练依赖) · [准备 MeanVC2 源码](../trainer/README.md#准备-meanvc2-源码) · [通用模型](model-setup.md#通用模型)

在仓库根目录运行以下命令。

```bash
uv run --project trainer --locked python mobile/tools/export_voicepack.py \
  --checkpoint /private/training/selected.safetensors \
  --registration /private/registration.npy --step 1000 \
  --name '我的音色' --work mobile/traces/custom-export
```

每次导出使用新的工作目录。完成后导入 `mobile/traces/custom-export/result.voicepack.zip`。

## 兼容性依据

- 通用模型版本与哈希：[shared-models.json](../mobile/shared-models.json)。
- 包生成与清单构造：[export_voicepack.py](../mobile/tools/export_voicepack.py)。
- 应用端格式与兼容性校验：[VoicePack.java](../mobile/app/src/main/java/org/eien/rekoe/VoicePack.java)。
