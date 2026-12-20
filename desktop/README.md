# ReKoe 桌面试听

## 前置依赖

- x86-64 Linux、`uv`、C++17 编译器和 `curl`。
- 用于试听的 `.rekoevoice` 或已有的 `.voicepack.zip` 音色包。[制作音色包](../trainer/README.md)

## 启动

下载并解包通用模型，在 ReKoe 仓库根目录执行以下命令。[通用模型](../docs/model-setup.md#通用模型)

```bash
uv sync --project desktop --locked
uv run --project desktop --locked python -m desktop.server
```

## 导入音色包并试听

1. 打开 [桌面试听页面](http://127.0.0.1:8765)，点击「导入音色包」，选择 `.rekoevoice` 或 `.voicepack.zip` 文件。
2. 选择目标音色，录音或上传 0.5–60 秒的音频，点击「开始变声」。

可以继续导入其他音色包。重启服务后，重新导入要使用的音色包。

## 可选配置

- **自定义模型目录。** 在启动命令中用 `--shared-dir` 指定解包后的通用模型目录。
- **启用语音门控。** 准备输入检测模型，重启服务，在页面勾选「启用语音门控」。[输入检测模型](../docs/model-setup.md#输入检测模型)
- **从可信局域网访问。** 在启动命令中添加 `--host 0.0.0.0`。在另一台电脑的浏览器打开服务所在电脑的 IP 地址和 `8765` 端口。通过局域网 HTTP 可上传音频，远程使用麦克风需要 HTTPS。[浏览器麦克风权限](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia#security)
