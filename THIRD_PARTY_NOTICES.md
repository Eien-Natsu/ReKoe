# 第三方许可

| 项目 | 使用范围 | 许可 |
| --- | --- | --- |
| [MeanVC2](https://github.com/ASLP-lab/MeanVC2) | 核心变声推理、目标音色微调与模型导出；[预训练模型](https://huggingface.co/ASLP-lab/MeanVC2)及其转换结果 | [Apache-2.0](licenses/Apache-2.0.txt) |
| [MeanVC](https://github.com/ASLP-lab/MeanVC) | 通用声码器 ONNX 导出所依赖的 Vocos backbone 实现 | [Apache-2.0](licenses/Apache-2.0.txt)；其中 Vocos 的许可见 Vocos 行 |
| [WeNet](https://github.com/wenet-e2e/wenet) | MeanVC2 提供的 Fast-U2++ 编码器 | [Apache-2.0](licenses/Apache-2.0.txt) |
| [Vocos](https://github.com/gemelo-ai/vocos) | MeanVC 中的 Vocos 实现及 ReKoe 的声码器导出适配 | [MIT](licenses/vocos-LICENSE.txt)，Copyright (c) 2023 Charactr Inc. |
| [Silero VAD](https://github.com/snakers4/silero-vad) | 输入检测模型及参考适配 | [MIT](licenses/silero-vad.txt)，Copyright (c) 2020-present Silero Team |
| [ONNX Runtime 1.23.2](https://github.com/microsoft/onnxruntime/tree/v1.23.2) | APK 中的推理运行库 | [MIT](licenses/onnxruntime-LICENSE.txt)，Copyright (c) Microsoft Corporation；[随附第三方声明](licenses/onnxruntime-ThirdPartyNotices.txt) |
| [LLVM libc++](https://android.googlesource.com/toolchain/llvm-project/+/d8003a456d14a3deb8054cdaa529ffbf02d9b262/libcxx/LICENSE.TXT) | Android NDK 27.2.12479018 提供的 C++ 运行库 | [Apache-2.0 with LLVM Exceptions 及上游保留的许可](licenses/libcxx-LICENSE.txt) |

MeanVC2 / MeanVC 归属于各自上游作者，所用版本见 [上游记录](https://github.com/Eien-Natsu/ReKoe/blob/main/runtime/upstream.lock.json)。
MeanVC2 的 Apache-2.0 声明见其 [README](https://github.com/ASLP-lab/MeanVC2/tree/13acf84c1bf135ea5edad9c245b345289b06b33e#-license--disclaimer)，模型许可见 [模型仓库](https://huggingface.co/ASLP-lab/MeanVC2)。

ReKoe 对上游进行了流式前端与训练修正、Android 原生移植，以及 ONNX 导出适配。
修改维护者为 `eien-natsu`，对应文件为 `runtime/patches/`、`runtime/export_onnx.py`、
`trainer/train_corrected.py` 和 `mobile/app/src/main/cpp/engine.cpp`。
