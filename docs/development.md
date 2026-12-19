# 开发测试

在 ReKoe 仓库根目录执行本页命令。

## 训练器测试

使用训练器的 Python 环境。[训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python -m unittest discover -s trainer -p 'test_*.py' -v
```

## 桌面服务测试

使用桌面试听的 Python 环境。[桌面试听](../desktop/README.md#启动)

```bash
.venv-desktop/bin/python -m pip install httpx
.venv-desktop/bin/python -m unittest desktop.test_server
```

## Android 测试

参照 Android 开发文档运行单元测试、设备测试和模型数值对照。[Android 开发](../mobile/README.md)
