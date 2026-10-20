# ReKoe Android

v0.3.0，Android 9+、arm64，包名 `org.eien.rekoe`。
首装没有目标音色，导入兼容音色包后才能开始变声。
支持耳机监听、录音回放和 WAV 导出；不提供其他应用的虚拟麦克风。

## 使用

从 [Release](https://github.com/Eien-Natsu/audio_machine_learning/releases/tag/v0.3.0)
下载并安装 `rekoe-0.3.0-arm64.apk`。点击导入图标，选择 `.voicepack.zip` 文件。
导入成功后立即选中该音色，重启会恢复选择。点击音色名称切换，删除图标移除当前音色。
移除最后一个音色后恢复空状态，仍可重新导入；已有录音保留。

连接耳机并勾选监听后，转换结果实时播放到耳机。未接耳机时只保存转换录音。
耳机断开会停止监听；处理或播放积压时停止转换并显示原因。
后台转换使用前台麦克风服务，通知中可停止。

## 非语音静音（尚未发布）

当前源码在麦克风与变声引擎之间接入 Silero VAD 6.2.0。
“非语音静音”默认开启，停止时可切换并保存选择。输出端没有新增门控或其他处理；
静音期间持续输入零值并正常推理，不跳过时间、不在句间重置模型。
现有音色包无需修改，音色切换和录音导出方式不变。已发布的 v0.3.0 不含此功能。

输入按 512 样本（32ms）采集，队列仍最多缓存约 480ms；变声窗口不变。
检测阈值为 0.5/0.35，起音缓存 64ms、尾部保持 96ms、渐变 5ms。
64ms 是门控保留的输入缓存，32ms 是检测步长，均不是端到端播放延迟。
开关只筛选语音／非语音，不区分佩戴者与其他说话人。

[input-model.json](input-model.json) 独立固定检测模型的版本和哈希，
构建时下载并校验，应用运行时无需联网。Silero 的 MIT 许可随安装包分发，
见 [许可证](licenses/silero-vad.txt)。检测模型不进入共享音色协议或用户音色包。

## 构建

需要 Linux/WSL、Python 3.11+、JDK 17+、curl 和 GitHub CLI：

```bash
gh release download v0.3.0 --repo Eien-Natsu/audio_machine_learning \
  --pattern 'rekoe-shared-models-v1.tar.gz' --dir mobile/releases
tar -xzf mobile/releases/rekoe-shared-models-v1.tar.gz
python3 mobile/tools/prepare_input_model.py
python3 tools/check_repository.py --assets
python3 mobile/tools/bootstrap.py --java-home /path/to/jdk
python3 mobile/tools/build.py --java-home /path/to/jdk --test
```

输出：`mobile/app/build/outputs/apk/debug/app-debug.apk`。
构建脚本只接受三个共享组件、已固定的输入检测模型及其清单和许可，
拒绝多余资产，防止把本地目标音色打入安装包。
新机器的 debug 签名和 APK 哈希可能不同。

## 模型边界

[shared-models.json](shared-models.json) 固定三个通用资产的 SHA-256：
ASR、Vocos 和 mel matrix。通用包没有目标 DiT、speaker embedding 或 GTM。
音色包格式见 [协议说明](../docs/voice-packs.md)。

原生引擎保持修正后的 fbank 网格、ASR 缓存、BN 插值、两步 ODE、
GTM、声码器重叠及交叉淡化。DiT 的 KV 缓存上限为 36/36/24/24 帧。
正常运行使用持续随机噪声；波形对照测试可以注入固定噪声。

## 本地验证

测试音色、录音和具名报告放在私有目录，参数显式指定：

```bash
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
.venv/bin/python mobile/tools/device.py --serial DEVICE_SERIAL --install --launch
.venv/bin/python mobile/tools/voicepack_smoke.py --serial DEVICE_SERIAL \
  --pack /private/voice-a.zip --second-pack /private/voice-b.zip --expect-empty
.venv/bin/python mobile/tools/live_smoke.py --serial DEVICE_SERIAL --java-home /path/to/jdk
.venv/bin/python mobile/tools/profile_resources.py --serial DEVICE_SERIAL --live-seconds 600
.venv/bin/python -m unittest discover -s mobile/tools -p 'test_*.py'
```

UI 测试会导入给定的本地包并执行删除，`--expect-empty` 仅用于全新安装。
麦克风测试会实际录音，输出保存在忽略的 `mobile/traces/` 下。
设备必须允许 ReKoe 录音；部分系统的 AppOps 设置会在运行时权限已授予后继续阻止麦克风，
遇到 `Cannot create AudioRecord` 时需要检查系统的应用录音权限。
资源工具在低电量或温度达到阈值时停止并保留部分报告。
RTF 是处理时间与输入音频时长之比，不等于耳机回环延迟。

波形对照工具 `capture_reference.py` 接收自己的 checkpoint、注册 embedding、
参考语音及输入 WAV；`verify_native.py` 比较同一份 C++ 引擎与 PyTorch 输出。
`device.py --probe --voice-id ID` 对已导入手机的音色执行相同对照。

输入筛选原生对照使用与 APK 相同的 C++ 源码及 ORT 1.23.2：

```bash
.venv/bin/python mobile/tools/verify_input_gate.py \
  --manifest /private/replay/manifest.json --voice-dir /private/voice
```

不传音色目录时只检查输入模块；传入时还核对完整变声链路，
以及关闭筛选后 32ms 与原 160ms 输入块的输出一致性。
包含任意分块、短尾帧、起音、保持、迟滞、复位及重复结束拒绝测试。
这是电脑端原生对照，不代替真机麦克风、耳机延迟和持续运行测试。
`live_session.json` 记录本次开关及采集块大小；`average_chunk_ms` 现在以 32ms
输入块为单位，不能直接与旧版的 160ms 块耗时比较。

本版本的功能验证范围及发布附件校验值见 [release.json](release.json)。
