# ReKoe

ReKoe 在 Android 手机上实时变声，支持自定义音色包和非语音静音。

## 开始使用

- **在 Android 上变声。** 在 Android 9 或更新版本的 arm64 手机上安装 `rekoe-0.7.0-arm64.apk`。打开应用，点击「导入音色包」选择兼容的 `.voicepack.zip`，再点击「开始变声」。首次变声时允许应用使用麦克风。[下载安装包](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)
- **在电脑上试听。** 用已有的音色包在浏览器里录音或上传音频，试听变声结果。[桌面试听](desktop/README.md)
- **从录音制作音色包。** 用目标说话人的录音训练音色，生成 Android 和桌面都能使用的 `.voicepack.zip`。[本地训练器](trainer/README.md)

## 开发

| 要完成的任务 | 指南 |
| --- | --- |
| 构建 APK 和运行设备测试 | [Android 开发](mobile/README.md) |
| 下载各流程所需的模型 | [模型准备](docs/model-setup.md) |
| 把已有训练结果打包成音色包 | [导出音色包](docs/voice-packs.md) |
| 试听非语音静音效果 | [录音回放](tools/README.md) |
| 维护模型适配和运行测试 | [模型运行时适配](runtime/README.md) |
| 准备 Android 发布 | [发布](docs/maintenance.md) |

[第三方许可](THIRD_PARTY_NOTICES.md)
