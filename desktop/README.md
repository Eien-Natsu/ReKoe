# ReKoe 桌面试听

## 前置依赖

- x86-64 Linux、带 `venv` 的 Python 3.11 或更新版本、C++17 编译器和 `curl`。
- 与通用模型兼容的 `.voicepack.zip`。[制作音色包](../trainer/README.md)

## 启动

下载并解包通用模型。将示例中的音色包路径换成实际路径，在仓库根目录运行。[通用模型](../docs/model-setup.md#通用模型)

```bash
python3 -m venv .venv-desktop
.venv-desktop/bin/python -m pip install -r desktop/requirements.txt
.venv-desktop/bin/python -m desktop.server --voice-pack /path/to/result.voicepack.zip
```

启动后，在浏览器打开 `http://127.0.0.1:8765`，录音或上传音频，点击「开始变声」。单次音频为 0.5–60 秒。可重复传入 `--voice-pack`，在页面上选择音色。

## 可选配置

- **自定义模型目录。** 在启动命令中用 `--shared-dir` 指定解包后的通用模型目录。
- **启用语音门控。** 准备输入检测模型，重启服务，在页面勾选「启用语音门控」。[输入检测模型](../docs/model-setup.md#输入检测模型)
- **从可信局域网访问。** 在启动命令中添加 `--host 0.0.0.0`。在另一台电脑的浏览器打开服务所在电脑的 IP 地址和 `8765` 端口。通过局域网 HTTP 可上传音频，远程使用麦克风需要 HTTPS。[浏览器麦克风权限](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia#security)
