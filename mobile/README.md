# Android 开发

## 构建

需要 x86-64 Linux（包括 WSL2）、Python 3.11 或更新版本、JDK 17 或更新版本，以及 curl。先下载并解包通用模型。[通用模型](../docs/model-setup.md#通用模型)

在仓库根目录运行以下命令，把 `/path/to/jdk` 换成 JDK 的安装目录。第一条命令下载构建工具，第二条命令准备输入检测模型、运行单元测试并生成 APK。

```bash
python3 mobile/tools/bootstrap.py --java-home /path/to/jdk
python3 mobile/tools/build.py --java-home /path/to/jdk --test
```

构建完成后，可将 `mobile/app/build/outputs/apk/debug/app-debug.apk` 安装到 Android 9 或更新版本的 arm64 手机。首次打开应用时，请准备好要导入的 `.voicepack.zip`。[制作音色包](../trainer/README.md)

## 测试

### 设备测试

先构建调试 APK。连接已启用调试的测试手机，运行 `adb devices`，将列表中该设备的序列号填到下方的 `DEVICE_SERIAL`。如果使用自定义路径的 ADB，可为设备脚本传入 `--adb`。

以下命令以尚未导入音色的测试安装为例。准备两个名称和 ID 不同的兼容音色包，替换示例路径。测试会在设备上导入、切换和删除音色。首次运行测试工具时，先创建 Python 环境并安装依赖。

```bash
python3.11 -m venv .venv-android-test
.venv-android-test/bin/python -m pip install numpy soundfile
```

在仓库根目录运行检查、安装和设备测试。

```bash
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
.venv-android-test/bin/python -m unittest discover -s mobile/tools -p 'test_*.py'
.venv-android-test/bin/python mobile/tools/device.py --serial DEVICE_SERIAL --install --launch
.venv-android-test/bin/python mobile/tools/voicepack_smoke.py --serial DEVICE_SERIAL \
  --pack /private/voice-a.zip --second-pack /private/voice-b.zip --expect-empty
.venv-android-test/bin/python mobile/tools/live_smoke.py --serial DEVICE_SERIAL --java-home /path/to/jdk
.venv-android-test/bin/python mobile/tools/profile_resources.py --serial DEVICE_SERIAL --live-seconds 600
```

### 模型数值对照

运行电脑端数值对照前，按构建步骤准备工具和模型，安装训练依赖，并在仓库根目录安装对照工具使用的 Zig。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
python3.11 -m venv mobile/.tools/venv
mobile/.tools/venv/bin/python -m pip install ziglang==0.14.1
```

#### 门控对照

门控对照可使用录音回放生成的 `manifest.json`。需要同时验证变声时，把解压后的音色包目录传给 `--voice-dir`。[生成录音清单](../tools/README.md)

```bash
uv run --project trainer --locked python mobile/tools/verify_input_gate.py \
  --manifest /private/replay/manifest.json --voice-dir /private/voice
```

#### 变声波形对照

准备 MeanVC2 源码、训练模型及 `models/vocos.pt`，以及同一次训练生成的权重、注册文件和音色包。将用作测试输入的录音保存为 16 kHz 单声道 WAV。参考录音应来自目标说话人。[准备 MeanVC2 源码](../trainer/README.md#准备-meanvc2-源码) · [配置训练模型](../trainer/README.md#准备训练和导出所需的模型) · [Vocos 权重](../runtime/README.md#重建声码器或运行对比评估)

在仓库根目录运行以下命令，替换示例路径。第一条生成参考音频，第二条检查电脑端输出。

```bash
uv run --project trainer --locked python mobile/tools/capture_reference.py \
  --checkpoint /path/to/selected.safetensors --registration /path/to/registration.npy \
  --reference /path/to/target.wav --inputs /path/to/source.wav --out mobile/traces/parity
uv run --project trainer --locked python mobile/tools/verify_native.py --model-dir /path/to/unpacked-voice
```

检查真机时，参照设备测试步骤安装调试 APK，并导入同一音色包。在下面的命令中替换设备序列号，`ID` 取自音色包的 `manifest.json`。

```bash
.venv-android-test/bin/python mobile/tools/device.py --probe --serial DEVICE_SERIAL --voice-id ID
```

测试产物位于 `mobile/traces/`。
已发布附件的哈希和验证记录见 [release.json](release.json)。

## 设备排查

出现 `Cannot create AudioRecord` 时，先在 Android 设置中确认 ReKoe 有麦克风权限。权限已开启时，可用 `adb shell appops get org.eien.rekoe RECORD_AUDIO` 检查系统是否仍在阻止录音。
