# 发布

先构建待发布的 APK 并完成设备测试。[Android 构建与测试](../mobile/README.md)

在仓库根目录运行以下命令，确认 APK 中的模型、清单和许可文件与本次发布匹配。

```bash
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
git diff --check
```

将版本、发布附件的 SHA-256 和验证结果写入 `mobile/release.json`，在 `docs/releases/` 下为对应版本新增发布说明。[发布记录](../mobile/release.json)
