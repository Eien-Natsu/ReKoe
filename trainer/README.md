# ReKoe 本地训练器

从单一目标说话人的本地音频微调 MeanVC2，生成 Android 应用可导入的音色包。
训练、素材和输出均在本机管理。先按 [上游适配说明](../spike/README.md)
准备 CUDA 环境、固定版本的上游代码、预训练权重和通用 Android 模型。

## 运行

在仓库根目录执行：

```bash
.venv/bin/python -m pip install -r trainer/requirements.txt
.venv/bin/python trainer/pipeline.py --check
.venv/bin/python trainer/pipeline.py \
  --input /private/target-audio --name '我的音色' \
  --work trainer/runtime/my-voice
```

输入目录支持 WAV、MP3、FLAC、M4A、OGG、Opus 和 AAC，不递归子目录。
`--work` 必须是新目录，已有输出不会被覆盖。输出为
`result.voicepack.zip`，可直接通过应用的文件选择器导入。
中断后不恢复训练进度；重试时使用新的工作目录。

素材总长最多 30 分钟，至少需要 3 分钟可用的干净单人语音。
预处理使用 Silero VAD 6.2.0，保留至少一半为语音的 3-10 秒非重叠片段，
剔除过静、严重削波及重复片段。它不分离说话人，也不消除背景音乐。

## 训练与导出

使用 120ms+40ms 模型、FP32、80 epochs、batch 8、学习率 5e-5，seed 666。
注册、训练和验证使用不同片段，但不保证来自不同录音场次。
每 200 步按验证集 EMA loss 选择权重；基础模型胜出时不生成未微调的成品。

音色包包含完整目标 DiT，不是 LoRA 或差分。GTM 用所选权重重新计算，
导出时检查多种输入长度的 ONNX/PyTorch 数值一致性及通用模型哈希。
具体格式和已有训练结果的导出方法见[音色包说明](../docs/voice-packs.md)。

`job.json` 记录本次训练的 UUID、显示名称和文件槽位，`progress.json`
记录阶段，`result.json` 记录输出哈希和校验结果。准备好的工作目录也可
直接使用 `--work` 执行；`--export-only` 仅重新导出已完成训练的工作目录。
所有工作目录和目标模型均应保留在忽略目录或仓库外，不加入 Git。

```bash
.venv/bin/python -m unittest discover -s trainer -p 'test_*.py' -v
```

单元测试不使用 GPU；真实训练和听感需要用自己的素材另行验证。
