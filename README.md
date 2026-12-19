# ReKoe

ReKoe 是一个支持自定义音色包的 Android 端侧变声应用。
支持实时变声和非语音静音。

## 开始使用

- **在 Android 上变声。** 下载并安装 `rekoe-0.7.0-arm64.apk`（Android 9+、arm64），在应用中导入已有的兼容音色包（`.voicepack.zip`）。[下载 ReKoe v0.7.0](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)
- **在电脑上试听。** 准备通用模型和兼容音色包，启动本地服务，在浏览器里录音或上传音频。[桌面试听](desktop/README.md)
- **从录音制作音色包。** 如果手头只有目标说话人的录音，可以在带 CUDA 的电脑上训练并生成 `.voicepack.zip`，供 Android 和桌面使用。[本地训练器](trainer/README.md)

## 开发

自行构建 APK 的步骤见 [Android 开发](mobile/README.md#构建)。

| 目录 | 内容 |
| --- | --- |
| [mobile/](mobile/README.md) | Android 应用构建与测试 |
| [desktop/](desktop/README.md) | 电脑端浏览器录音与变声试听 |
| [trainer/](trainer/README.md) | 从音频素材生成音色包 |
| [runtime/](runtime/README.md) | 模型运行时适配、上游版本与测试 |
| [tools/](tools/README.md) | 自录音回放与开发工具 |
| [docs/model-setup.md](docs/model-setup.md) | 各流程所需模型的下载与存放步骤 |
| [docs/voice-packs.md](docs/voice-packs.md) | 已有训练结果导出与音色包兼容性依据 |

[第三方许可](THIRD_PARTY_NOTICES.md)
