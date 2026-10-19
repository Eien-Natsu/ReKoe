# MeanVC2 训练与适配

ReKoe 使用上游 MeanVC2 的单目标 DiT 微调，并将推理导出到 Android。
本目录保存可复用的运行时修正、特征提取、训练、ONNX 适配和回归测试。
目标素材及实验报告由使用者在本地管理。

## 上游代码

实际版本和补丁见 [upstream.lock.json](upstream.lock.json)：

```bash
git clone https://github.com/ASLP-lab/MeanVC2.git third_party/MeanVC2
git -C third_party/MeanVC2 checkout 0d39c8ae416a37edb9884db67334e4b9d0c3e308
git -C third_party/MeanVC2 apply ../../spike/patches/meanvc2-runtime-training.patch
git clone https://github.com/ASLP-lab/MeanVC.git third_party/MeanVC
git -C third_party/MeanVC checkout fe5286ae205a26ad4eba64395513130bd5974b46
```

另需按上游说明准备预训练权重，放到 `models/`：
`fastu2pp_160ms.pt`、`meanvc2_120ms_40ms.safetensors`、`vocos.pt`、
`wavlm_large_finetune.pth`、`wavlm_large_cfg.pt`。
40ms 诊断测试还使用对应的 80ms ASR 和 40ms DiT。
注册及训练必须使用同一个纠正后的 WavLM-Large 架构配置，参考
[wavlm_large_config.json](wavlm_large_config.json)。
完整训练需要 CUDA PyTorch 环境及上游训练依赖；`requirements.txt` 不是完整环境锁文件。

## 流程

[本地训练器](../trainer/README.md)负责音频准备、特征提取、训练选择和音色包导出。
训练设置为 FP32、batch 8、max_len 960、80 epochs、lr 5e-5、warmup 100、seed 666，
每 200 步验证。只训练 DiT，ASR、speaker encoder 和 Vocos 保持固定。

`train_corrected.py` 显式加载预训练权重后调用上游 Trainer，
以保留验证集的 EMA 损失选择 checkpoint，包含第零步基线。
`extract_xvector_runtime.py` 使用与注册一致的 speaker 特征；
导出时重算 GTM，原生端执行动态 KV 缓存截断。
训练、验证、注册片段及哈希互不重叠，但不保证录制场次独立。

```bash
.venv/bin/python -m unittest discover -s spike -p 'test_*.py' -v
```

测试覆盖流式声学前端、checkpoint 切换后的 GTM 更新和 WavLM 配置。
`export_onnx.py`、`fbank_ref.py` 和 `android/fbank_impl.h` 为移动推理提供实现。
`eval_finetune.py` 和 `prepare_retrain.py` 保留通用诊断辅助函数。
