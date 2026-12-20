# 部署 Android 应用

## 前置依赖

- Android 9 或更新版本的 arm64 手机。
- 用于变声的 `.rekoevoice` 或已有的 `.voicepack.zip` 音色包。[制作音色包](../trainer/README.md)
- 从源码构建时，还需要 ReKoe 仓库、x86-64 Linux（Windows 可用 WSL2）、Python 3.11 或更新版本、JDK 17 或更新版本，以及 `curl`。

## 安装发布版

下载 `rekoe-0.7.0-arm64.apk`，在手机上打开并安装。[ReKoe v0.7.0 发布页](https://github.com/Eien-Natsu/ReKoe/releases/tag/v0.7.0)

## 从源码构建并安装

下载并解包通用模型。将 `/path/to/jdk` 换成 JDK 的安装目录，在仓库根目录运行以下命令。[通用模型](model-setup.md#通用模型)

```bash
python3 mobile/tools/bootstrap.py --java-home /path/to/jdk
python3 mobile/tools/build.py --java-home /path/to/jdk
```

将生成的 `mobile/app/build/outputs/apk/debug/app-debug.apk` 复制到手机，在手机上打开并安装。

## 导入音色包

将音色包复制到手机。打开 ReKoe，点击「导入音色包」并选择 `.rekoevoice` 或 `.voicepack.zip` 文件。导入后点击「开始变声」，按系统提示允许使用麦克风。
