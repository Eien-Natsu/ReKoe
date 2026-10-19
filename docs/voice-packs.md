# ReKoe 音色包

音色包复用应用内通用模型，只包含目标 DiT 与对应音色条件。
通过系统文件选择器导入，成功后立即切换；转换期间禁用音色管理。

## 格式 v1

ZIP 根目录恰好包含五个文件：

| 文件 | 内容 |
| --- | --- |
| `manifest.json` | UTF-8 清单，最大 64 KiB |
| `dit.onnx` | FP32 120ms DiT，最大 100 MiB |
| `spks.f32` | little-endian FP32 `[1,256]`，1024 字节 |
| `gtm_k.f32` | little-endian FP32 `[1,32,256]`，32768 字节 |
| `gtm_v.f32` | little-endian FP32 `[1,32,256]`，32768 字节 |

清单字段：`format_version: 1`、唯一的 `id`、显示名称 `name`、
`engine: meanvc2-120ms-40ms-fp32-s2-v1`、`shared_assets`、`assets`。
ID 匹配 `[a-z0-9][a-z0-9_-]{0,79}`；名称为 1-64 个 UTF-16 code unit，无控制字符。
`shared_assets` 包含 ASR、Vocos、mel matrix 的 SHA-256，必须与
[共享清单](../mobile/shared-models.json)一致。
`assets` 包含四个音色文件的 `bytes` 和 `sha256`。

GTM 必须由所选微调权重和注册 embedding 重新计算。
格式固定 16 kHz、120ms+40ms、两步 ODE、FP32 和既定 KV 缓存协议。
本协议是完整目标 DiT 分发，不是 LoRA 或权重差分。

## 导入行为

临时目录解包后，检查文件集合、路径、尺寸、哈希、浮点有效性及兼容标识，
再加载原生引擎进行短输入验证。验证成功才提交安装和切换。
失败清理临时文件并保留原选择；同一包重复导入不会新增副本。
相同 ID 的不同内容拒绝覆盖，请为新版本生成新 ID。

每个音色保存在 `files/voices/<id>/`，通用模型只存储一份。
移除当前音色时选择另一个可加载的音色；移除最后一个音色后停止提供转换入口，
直到再次导入。录音不会随音色删除。
SHA-256 提供完整性与兼容校验，不是发布者签名。

## 生成

使用[本地训练器](../trainer/README.md)从音频素材微调并生成音色包。
也可导出自己的既有训练结果：

```bash
.venv/bin/python mobile/tools/export_voicepack.py \
  --checkpoint /private/training/selected.safetensors \
  --registration /private/registration.npy --step 1000 \
  --name '我的音色' --work mobile/traces/custom-export
```

输出 `result.voicepack.zip`。导出器使用新 UUID，拒绝复用已有工作目录，
并验证 ONNX 与 PyTorch 在多种输入长度下的一致性。
原始语料、参考音频和中间训练文件不包含在音色包内。
