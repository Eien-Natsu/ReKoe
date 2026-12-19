# ReKoe

ReKoe 是一个支持自定义音色包的 Android 端侧变声应用。
支持实时变声和非语音静音。

## 下载与使用

[下载 ReKoe v0.7.0](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)
适用于 Android 9+、arm64。

1. 安装 `rekoe-0.7.0-arm64.apk`。
2. 使用 [本地训练器](trainer/README.md)生成目标音色包，或准备已有的兼容音色包。
3. 在应用中导入音色包并开始变声。

## 开发

构建和测试步骤见 [Android 开发](mobile/README.md)。
训练环境准备见 [上游适配说明](runtime/README.md)。

| 目录 | 内容 |
| --- | --- |
| [mobile/](mobile/README.md) | Android 应用构建与测试 |
| [desktop/](desktop/README.md) | 电脑端浏览器录音与变声试听 |
| [trainer/](trainer/README.md) | 从音频素材生成音色包 |
| [runtime/](runtime/README.md) | 上游环境准备与适配测试 |
| [tools/](tools/README.md) | 自录音回放与开发工具 |
| [docs/voice-packs.md](docs/voice-packs.md) | 已有训练结果导出与音色包兼容性依据 |

[第三方许可](THIRD_PARTY_NOTICES.md)
