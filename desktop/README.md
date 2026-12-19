# ReKoe 桌面试听

在浏览器上传或录制一段音频，用 ReKoe 的 Android ONNX 模型和兼容音色包变声。结果可直接试听和下载为 16 kHz 单声道 WAV。每次处理一段 0.5–60 秒的录音。

## 启动

在仓库根目录运行。Linux x86-64 需要 Python 3.11+、C++17 编译器和 curl。下例使用 Python 3.11。首次启动会准备对应版本的桌面 ONNX Runtime 并编译原生推理入口。已有的 `mobile/.tools/ort-host` 可以直接复用。

```bash
python3.11 -m venv .venv-desktop
.venv-desktop/bin/python -m pip install -r desktop/requirements.txt
.venv-desktop/bin/python -m desktop.server --voice-pack /path/to/result.voicepack.zip
```

浏览器打开 [127.0.0.1:8765](http://127.0.0.1:8765)。可以重复传入 `--voice-pack`，在网页选择音色。共享模型默认取自 `mobile/app/src/main/assets/shared/`，可用 `--shared-dir` 指定位置。缺少共享模型时，只需按 [模型下载步骤](../mobile/README.md#构建)获取并解压通用模型包。

语音门控默认关闭。需要启用时，运行 `.venv-desktop/bin/python mobile/tools/prepare_input_model.py`，然后重启服务。浏览器首次授权录音后会刷新录音设备列表，可从中选择外接麦克风。

局域网试听可以在可信网络使用 `--host 0.0.0.0`，然后从另一台电脑打开运行服务的电脑的地址。远程页面通过 HTTPS 才能在浏览器使用麦克风。普通局域网 HTTP 可上传录音。 [浏览器麦克风权限](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia#security)

## 检查

```bash
.venv-desktop/bin/python -m pip install httpx
.venv-desktop/bin/python -m unittest desktop.test_server
```
