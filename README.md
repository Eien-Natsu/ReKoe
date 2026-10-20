# ReKoe

ReKoe 是一个支持自定义音色包的 Android 端侧变声应用，基于 MeanVC2 单目标微调。
麦克风输入在手机本地实时转换，支持耳机监听、录音回放和 WAV 导出。

应用不预装目标音色。导入自己的音色包后，可以选择、切换或移除音色；
所有推理均在手机运行。应用不替换其他应用的麦克风输入。

## 下载与使用

[下载 ReKoe v0.4.0](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.4.0)
适用于 Android 9+、arm64。安装包使用 debug 签名。

1. 安装 `rekoe-0.4.0-arm64.apk`。
2. 使用 [本地训练器](trainer/README.md)生成目标音色包，或准备已有的兼容音色包。
3. 在应用中点击导入图标，选择音色包 ZIP，然后开始变声。

## 开发

Android 构建环境为 Linux/WSL、Python 3.11+、JDK 17+、curl 和 GitHub CLI。
按 [Android 开发说明](mobile/README.md)准备通用模型、构建 APK 和运行测试，
构建应用无需目标语料或重新训练。生成音色包需另行准备 CUDA 环境、上游代码和预训练权重，
见 [本地训练器](trainer/README.md)及[上游适配说明](spike/README.md)。

| 目录 | 内容 |
| --- | --- |
| [mobile/](mobile/README.md) | Android 界面、音频服务、原生 ONNX 推理和设备测试工具 |
| [trainer/](trainer/README.md) | 本地音频处理、目标音色微调、模型导出与音色包生成 |
| [spike/](spike/README.md) | 上游适配、特征提取、训练和导出依赖 |
| [input_audio/](input_audio/README.md) | 非语音静音回放、呼吸检测对照与试听工具 |
| [docs/voice-packs.md](docs/voice-packs.md) | 音色包格式与兼容性 |

支持 Silero 输入端非语音静音，可在应用中开关。
