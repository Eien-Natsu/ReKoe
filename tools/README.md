# 录音回放

用自己的录音试听非语音静音效果。回放页面可以分别播放原音、保留的声音和被静掉的声音。

安装训练器的 Python 依赖后，在仓库根目录运行以下命令。将 `--inputs` 后的路径换成自己的录音，多声道录音用 `--channel` 选择从 0 开始的声道编号。每次运行用 `--out` 指定一个尚不存在的输出目录。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python -m tools.replay_input_gate \
  --inputs /private/heavy-breath.m4a /private/quiet-speech.m4a \
  --channel 0 --out tools/traces/input-gate
```

在浏览器中打开输出目录里的 `index.html` 试听。已有录音清单时，可用 `--manifest` 传入清单文件路径。

## 对照 Android 的门控结果

按数值对照步骤准备 Android 测试工具，再将本次回放生成的 `manifest.json` 用作测试输入。`--voice-dir` 指向解压后的音色包目录，提供该目录时会同时对照变声结果。[准备数值对照工具](../mobile/README.md#模型数值对照)

```bash
uv run --project trainer --locked python mobile/tools/verify_input_gate.py \
  --manifest tools/traces/input-gate/manifest.json --voice-dir /private/voice
```

## 测试回放工具

安装训练依赖后，在仓库根目录运行单元测试。

```bash
uv run --project trainer --locked python -m unittest discover -s tools -p 'test_*.py' -v
```
