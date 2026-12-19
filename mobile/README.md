# Android 开发

## 构建

需要 Linux/WSL、Python 3.11+、JDK 17+、curl 和 GitHub CLI：

```bash
gh release download v0.7.0 --repo Eien-Natsu/ReKoe \
  --pattern 'rekoe-shared-models-v1.tar.gz' --dir mobile/releases
tar -xzf mobile/releases/rekoe-shared-models-v1.tar.gz
python3 mobile/tools/prepare_input_model.py
python3 tools/check_repository.py --assets
python3 mobile/tools/bootstrap.py --java-home /path/to/jdk
python3 mobile/tools/build.py --java-home /path/to/jdk --test
```

输出：`mobile/app/build/outputs/apk/debug/app-debug.apk`。

模型版本及兼容性依据：
[通用模型清单](shared-models.json)、[输入检测模型清单](input-model.json)、
[音色包生成](../docs/voice-packs.md)。

## 测试

### 设备测试

设备测试使用专用测试安装，并准备两个兼容音色包。
音色包测试会导入并删除给定的测试音色。全新安装时使用 `--expect-empty`。
Python 测试工具需要 NumPy 和 SoundFile，可安装到已有虚拟环境，也可按下例创建测试环境。

```bash
python3.11 -m venv .venv-android-test
.venv-android-test/bin/python -m pip install numpy soundfile
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
.venv-android-test/bin/python -m unittest discover -s mobile/tools -p 'test_*.py'
.venv-android-test/bin/python mobile/tools/device.py --serial DEVICE_SERIAL --install --launch
.venv-android-test/bin/python mobile/tools/voicepack_smoke.py --serial DEVICE_SERIAL \
  --pack /private/voice-a.zip --second-pack /private/voice-b.zip --expect-empty
.venv-android-test/bin/python mobile/tools/live_smoke.py --serial DEVICE_SERIAL --java-home /path/to/jdk
.venv-android-test/bin/python mobile/tools/profile_resources.py --serial DEVICE_SERIAL --live-seconds 600
```

### 模型数值对照

输入门控和波形对照使用训练器环境中的 Python 参考模型。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python mobile/tools/verify_input_gate.py \
  --manifest /private/replay/manifest.json --voice-dir /private/voice
```

波形对照测试的准备步骤见 `uv run --project trainer --locked python mobile/tools/capture_reference.py --help`。
电脑端运行 `verify_native.py`，真机运行 `device.py --probe --voice-id ID`。

测试产物位于 `mobile/traces/`。
已发布附件的哈希和验证记录见 [release.json](release.json)。

## 设备排查

出现 `Cannot create AudioRecord` 时，检查系统录音权限及 AppOps：
部分系统会在运行时权限已授予后继续通过 AppOps 阻止录音。
