# 输入筛选实验

## 运行

使用已有的研究环境，准备配套的 PyTorch 和 torchaudio：

```sh
.venv/bin/python -m pip install -r input_audio/requirements.txt
.venv/bin/python -m input_audio.prepare --out input_audio/runtime/materials
.venv/bin/python -m input_audio.evaluate \
  --manifest input_audio/runtime/materials/manifest.json \
  --out input_audio/runtime/comparison
.venv/bin/python -m unittest input_audio.test_core -v
```

打开 `input_audio/runtime/comparison/index.html` 试听。

加入自己的录音时，向准备命令追加 `--local /private/example.wav`。
多声道录音向评估命令追加 `--channel 0` 选择声道。
每次运行使用新的输出目录。

## 数据来源

示例来自 [Respiro-en](https://github.com/ydqmkkx/Respiro-en)。
其测试集的呼吸标注可通过以下流程取得：

```sh
.venv/bin/python -m input_audio.prepare \
  --out input_audio/runtime/public-test --public-breath-test
.venv/bin/python -m input_audio.evaluate \
  --manifest input_audio/runtime/public-test/manifest.json \
  --out input_audio/runtime/public-comparison
.venv/bin/python -m input_audio.summarize input_audio/runtime/public-comparison
```

数据源为 1.2 GB 的 [LibriTTS-R test_clean](https://www.openslr.org/141/)，
许可为 CC BY 4.0。已有压缩包可用 `--archive /path/to/test_clean.tar.gz` 指定。

这些素材是经过修复的英语朗读录音。头套内粗重呼吸的效果评估使用自行录制的素材；
语音保留评估需要标注轻声、清辅音和句尾。
背景噪声与变声对照结果见 [输入处理结论](../docs/input-audio-findings.md)。
