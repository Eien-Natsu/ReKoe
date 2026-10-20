# 本地训练器

从目标说话人的音频生成应用可导入的音色包。

## 准备

按 [训练环境说明](../runtime/README.md)准备 CUDA 环境、上游代码、预训练权重和通用 Android 模型。
准备 3–30 分钟干净的单人语音，将音频文件放入同一个输入目录。

## 运行

在仓库根目录执行，每次训练使用新的工作目录：

```bash
.venv/bin/python -m pip install -r trainer/requirements.txt
.venv/bin/python trainer/pipeline.py --check
.venv/bin/python trainer/pipeline.py \
  --input /private/target-audio --name '我的音色' \
  --work trainer/runtime/my-voice
```

完成后导入 `trainer/runtime/my-voice/result.voicepack.zip`。

对已完成训练的工作目录重新导出：

```bash
.venv/bin/python trainer/pipeline.py --work trainer/runtime/my-voice --export-only
```

已有模型的导出方法见 [音色包生成](../docs/voice-packs.md)。

## 测试

```bash
.venv/bin/python -m unittest discover -s trainer -p 'test_*.py' -v
```
