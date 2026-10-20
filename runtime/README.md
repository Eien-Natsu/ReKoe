# 运行时适配与训练环境

## 上游代码

版本和补丁依据见 [upstream.lock.json](upstream.lock.json)：

```bash
git clone https://github.com/ASLP-lab/MeanVC2.git third_party/MeanVC2
git -C third_party/MeanVC2 checkout 0d39c8ae416a37edb9884db67334e4b9d0c3e308
git -C third_party/MeanVC2 apply ../../runtime/patches/meanvc2-runtime-training.patch
git clone https://github.com/ASLP-lab/MeanVC.git third_party/MeanVC
git -C third_party/MeanVC checkout fe5286ae205a26ad4eba64395513130bd5974b46
```

## 环境与权重

准备 CUDA PyTorch 环境、上游训练依赖及 [项目附加依赖](requirements.txt)。

按上游说明准备预训练权重，放到 `models/`：
`fastu2pp_160ms.pt`、`meanvc2_120ms_40ms.safetensors`、`vocos.pt`、
`wavlm_large_finetune.pth`、`wavlm_large_cfg.pt`。

注册及训练共用 [wavlm_large_config.json](wavlm_large_config.json) 中的纠正配置。
通用 Android 模型的下载步骤见 [Android 构建](../mobile/README.md)。

## 训练与测试

训练入口见 [本地训练器](../trainer/README.md)。

```bash
.venv/bin/python -m unittest discover -s runtime -p 'test_*.py' -v
```
