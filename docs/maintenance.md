# 发布

将发布附件 `togawa-sakiko-jp.rekoevoice` 和 `iseri-nina.rekoevoice` 放在 `mobile/releases/`。也可使用导出时的文件名 `豊川祥子.rekoevoice` 和 `井芹仁菜.rekoevoice`。构建脚本会根据发布音色清单核对文件。[发布音色清单](../mobile/builtin-voices.json)

准备 Android 工具链和通用模型，然后在仓库根目录运行以下命令。用设备测试的 `--expect-builtin` 选项验证首次启动、切换音色和重新启动。[Android 构建与测试](../mobile/README.md)

```bash
python3 mobile/tools/build.py --java-home /path/to/jdk --test --builtin-voices
python3 tools/check_repository.py --assets --builtin-voices --apk mobile/app/build/outputs/apk/debug/app-debug.apk
git diff --check
```

将版本、发布附件的 SHA-256 和验证结果写入 `mobile/release.json`，在 `docs/releases/` 下为对应版本新增发布说明。[发布记录](../mobile/release.json)
