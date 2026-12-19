# ReKoe 桌面试听

在浏览器上传或录制一段音频，用已有的音色包试听变声效果。每次可处理 0.5–60 秒的音频，结果可试听并下载为 16 kHz 单声道 WAV。

## 启动

需要 x86-64 Linux、Python 3.11 或更新版本、C++17 编译器和 curl。先准备通用模型和一个兼容的 `.voicepack.zip`。[通用模型](../docs/model-setup.md#通用模型) · [制作音色包](../trainer/README.md)

在仓库根目录运行以下命令，将 `/path/to/result.voicepack.zip` 换成自己的音色包路径。示例使用 Python 3.11。首次启动会联网下载运行所需的组件。

```bash
python3.11 -m venv .venv-desktop
.venv-desktop/bin/python -m pip install -r desktop/requirements.txt
.venv-desktop/bin/python -m desktop.server --voice-pack /path/to/result.voicepack.zip
```

在浏览器打开 [本地试听页面](http://127.0.0.1:8765)，录音或上传音频，再点击「开始变声」。可传入多个 `--voice-pack`，在页面上选择音色。通用模型放在自定义目录时，通过 `--shared-dir` 指定该目录。

录音时在浏览器里允许使用麦克风，再从列表中选择输入设备。要静掉呼吸声等非语音声音，先准备输入检测模型，重启服务后勾选「启用语音门控」。[输入检测模型](../docs/model-setup.md#输入检测模型)

局域网试听可以在可信网络使用 `--host 0.0.0.0`，然后从另一台电脑打开运行服务的电脑的地址。远程页面通过 HTTPS 才能在浏览器使用麦克风。普通局域网 HTTP 可上传录音。 [浏览器麦克风权限](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia#security)

## 测试桌面服务

创建上面的桌面 Python 环境后，在仓库根目录运行测试。

```bash
.venv-desktop/bin/python -m pip install httpx
.venv-desktop/bin/python -m unittest desktop.test_server
```
