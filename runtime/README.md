# 模型运行时适配

`runtime/` 提供 MeanVC2 的模型加载、音色包所需的 ONNX 导出适配，以及语音门控的 Python 参考实现。训练器所用的 MeanVC2 提交与补丁记在上游锁定文件中。[上游版本与补丁记录](upstream.lock.json)

## 重建声码器或运行对比评估

重建通用声码器 `vocos.onnx` 时，`load_vocos_eager()` 会使用 MeanVC 的 Vocos 源码和 `models/vocos.pt`。微调对比评估脚本会读取 MeanVC 仓库中的示例音频。执行这些操作时，按上游版本记录将 MeanVC 检出到 `third_party/MeanVC/`。[声码器适配](export_onnx.py) · [Vocos 权重](../docs/model-setup.md#meanvc2-预训练权重) · [评估脚本](../trainer/eval_finetune.py)

## 适配测试

用训练器的 Python 环境，在仓库根目录运行适配测试。[安装训练依赖](../trainer/README.md#安装训练依赖)

```bash
uv run --project trainer --locked python -m unittest discover -s runtime -p 'test_*.py' -v
```
