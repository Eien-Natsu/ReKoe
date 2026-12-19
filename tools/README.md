# 自录音回放

回放工具使用训练环境中的 Silero 和 ONNX Runtime。在仓库根目录运行以下命令。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python -m tools.replay_input_gate \
  --inputs /private/heavy-breath.m4a /private/quiet-speech.m4a \
  --channel 0 --out tools/traces/input-gate
```

打开 `tools/traces/input-gate/index.html` 试听。
每次运行使用新的输出目录。

已有录音清单可通过 `--manifest /private/recordings/manifest.json` 载入。

使用回放生成的录音清单进行原生对照：

```bash
uv run --project trainer --locked python mobile/tools/verify_input_gate.py \
  --manifest tools/traces/input-gate/manifest.json --voice-dir /private/voice
```

其他设备测试见 [Android 测试](../mobile/README.md)。

```bash
uv run --project trainer --locked python -m unittest discover -s tools -p 'test_*.py' -v
```
