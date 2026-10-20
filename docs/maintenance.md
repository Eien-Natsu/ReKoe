# ReKoe 发布边界

Git 保存产品源码、上游版本及补丁、通用模型清单、可复用测试工具。
Release 仅保存 ReKoe APK、通用模型包和校验信息。

目标说话人的语料、参考音频、微调权重、音色包、试听页面及具名测试记录
属于本地实验资产，不提交源码仓库，也不作为公开 Release 附件。
生成物放在 `.gitignore` 覆盖的目录，长期归档放在仓库外的私有目录。
公开测试说明只记录功能检查、运行条件和明确的验证范围。

公开历史从 ReKoe 基线重新开始。旧研究历史及发布物在本地归档，
不要把旧分支、标签或 bundle 再次推送到远端。
当前仓库提交身份使用 `eien-natsu` 和 GitHub noreply 邮箱。

发布前运行：

```bash
python3 tools/check_repository.py --assets --apk mobile/app/build/outputs/apk/debug/app-debug.apk
git diff --check
```

构建与 APK 检查使用精确资产白名单，只允许三个通用模型组件、Silero 输入检测模型及相应清单和许可。
音色包需要独立的本地验证，不随应用发布流程自动上传。
