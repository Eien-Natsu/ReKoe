# 模型运行时适配

维护模型加载和音色包导出时，以记录中的 MeanVC2 版本和补丁为准。[上游版本与补丁记录](upstream.lock.json)

## 重建声码器或运行对比评估

重建 `vocos.onnx` 或重跑微调对比实验前，按版本记录将 MeanVC 检出到 `third_party/MeanVC/`。[上游版本记录](upstream.lock.json)

- 重建声码器时，将 `vocos.pt` 保存到 `models/`。[下载 Vocos 权重](https://huggingface.co/ASLP-lab/MeanVC2/resolve/main/vocos.pt) · [声码器导出适配](export_onnx.py)
- 重跑微调对比实验时，准备评估脚本指定的训练权重和参考录音。[评估脚本](../trainer/eval_finetune.py)

## 音色包格式

维护音色包时，检查导出的文件清单、通用模型校验值和应用端的导入规则。[音色包导出](../trainer/pipeline.py#L157) · [通用模型清单](../mobile/shared-models.json) · [Android 导入校验](../mobile/app/src/main/java/org/eien/rekoe/VoicePack.java)

## 适配测试

用训练器的 Python 环境，在仓库根目录运行适配测试。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python -m unittest discover -s runtime -p 'test_*.py' -v
```
