# 发布

构建与测试入口见 [Android 开发](../mobile/README.md)。

发布前校验：

```bash
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
git diff --check
```

将版本、附件哈希和本次验证结果更新到 [release.json](../mobile/release.json)，
发布说明放入 `docs/releases/`。
