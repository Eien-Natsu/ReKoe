# ReKoe

ReKoe 是一个支持自定义音色包的 Android 端侧变声应用，基于 MeanVC2 单目标微调。
麦克风输入在手机本地实时转换，支持耳机监听、录音回放和 WAV 导出。

应用不预装目标音色。导入自己的音色包后，可以选择、切换或移除音色；
所有推理均在手机运行。应用不替换其他应用的麦克风输入。

## 下载与使用

[下载 ReKoe v0.3.0](https://github.com/Eien-Natsu/audio_machine_learning/releases/tag/v0.3.0)
适用于 Android 9+、arm64。安装包使用 debug 签名。

1. 安装 `rekoe-0.3.0-arm64.apk`。
2. 使用 [本地训练器](trainer/README.md)生成目标音色包，或准备已有的兼容音色包。
3. 在应用中点击导入图标，选择音色包 ZIP，然后开始变声。

音色效果取决于素材和微调结果。发布物不包含测试说话人的素材、微调模型或音色包。

## 开发

| 目录 | 内容 |
| --- | --- |
| [mobile/](mobile/README.md) | Android 界面、音频服务、原生 ONNX 推理和设备测试工具 |
| [trainer/](trainer/README.md) | 本地音频处理、目标音色微调、模型导出与音色包生成 |
| [spike/](spike/README.md) | 上游适配、特征提取、训练和导出依赖 |
| [input_audio/](input_audio/README.md) | 开发中的非语音静音回放、呼吸检测对照与试听工具 |
| [docs/voice-packs.md](docs/voice-packs.md) | 音色包格式与兼容性 |
| [docs/maintenance.md](docs/maintenance.md) | 发布边界与仓库维护 |

APK 构建使用 Release 中的通用模型包，无需目标语料或重新训练。
当前源码已接入 Silero 输入端非语音静音；构建时额外取得固定哈希的检测模型，
详情见 [Android 开发说明](mobile/README.md)。此功能尚未包含在已发布的 v0.3.0 中。
本地训练需要另外准备 CUDA 环境、上游代码及预训练权重。

## 状态

当前引擎使用 16 kHz、120ms+40ms、FP32、两步 ODE，ONNX Runtime 1.23.2。
应用包名为 `org.eien.rekoe`。旧测试应用与 ReKoe 独立安装，旧数据不会自动迁入。
本地实验的音质评分和性能结果不作为当前发布版本的普遍效果承诺。

### 背景噪声测试结论

背景噪声测试确认：一般背景噪声对变声影响不大，不是当前需要解决的真实问题；
所测试的降噪方案也未能消除其对变声的残余影响，因此不推进通用背景降噪。
推测 ASR 可能已经起到了移除背景噪声的作用。
真实的问题是背景人声也会被变声，后续应聚焦保留扮演者语音、排除背景说话人。
实验依据与开发决策见 [输入处理结论](docs/input-audio-findings.md)。

上游代码和权重保持各自许可。目标素材、训练结果和测试报告由用户在本地管理，
不会因使用本项目而自动上传到 Git 或作为公开示例发布。
