# 音色包生成

从音频素材生成音色包，使用 [本地训练器](../trainer/README.md)。

## 导出现有训练结果

准备训练选出的权重及对应的注册 embedding：

```bash
.venv/bin/python mobile/tools/export_voicepack.py \
  --checkpoint /private/training/selected.safetensors \
  --registration /private/registration.npy --step 1000 \
  --name '我的音色' --work mobile/traces/custom-export
```

每次导出使用新的工作目录。完成后导入 `mobile/traces/custom-export/result.voicepack.zip`。

## 兼容性依据

- 通用模型版本与哈希：[shared-models.json](../mobile/shared-models.json)。
- 包生成与清单构造：[export_voicepack.py](../mobile/tools/export_voicepack.py)。
- 应用端格式与兼容性校验：[VoicePack.java](../mobile/app/src/main/java/org/eien/rekoe/VoicePack.java)。
