"""Local audio -> held-out target fine-tuning -> Android voice pack."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
RATE = 16000
ENGINE = "meanvc2-120ms-40ms-fp32-s2-v1"
ASSETS = ["dit.onnx", "spks.f32", "gtm_k.f32", "gtm_v.f32"]
FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov", ".ogg": "ogg", ".opus": "ogg", ".aac": "aac"}


class MaterialError(ValueError):
    pass


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def stage(work, message):
    write_json(work / "progress.json", {"stage": message, "updated": time.time()})
    print(message, flush=True)


def initialize(work, source, name):
    if not source.is_dir():
        raise ValueError("Input must be an audio directory")
    if not name.strip() or len(name.encode("utf-16-le")) // 2 > 64 or any(
        ord(c) < 32 or 127 <= ord(c) <= 159 for c in name
    ):
        raise ValueError("Name must contain 1-64 UTF-16 code units without control characters")
    files = sorted(p for p in source.iterdir() if p.is_file() and p.suffix.lower() in FORMATS)
    if not files:
        raise ValueError("Input directory contains no supported audio")
    work.mkdir(parents=True, exist_ok=False)
    (work / "input").mkdir()
    entries = []
    for slot, path in enumerate(files):
        shutil.copy2(path, work / "input" / f"{slot}{path.suffix.lower()}")
        entries.append({"slot": slot, "name": path.name})
    write_json(work / "job.json", {"id": str(uuid.uuid4()), "name": name, "files": entries})


def prepare(work, job):
    import numpy as np
    import soundfile as sf
    import torch
    from silero_vad import load_silero_vad, get_speech_timestamps
    from imageio_ffmpeg import get_ffmpeg_exe

    stage(work, "检测语音并准备素材")
    torch.set_num_threads(1)
    vad = load_silero_vad(onnx=True)
    data = work / "data"
    wavs = data / "wavs"
    wavs.mkdir(parents=True)
    records, seen, raw_seconds, speech_seconds = [], set(), 0., 0.
    for file in job["files"]:
        source = work / "input" / f"{file['slot']}{Path(file['name']).suffix.lower()}"
        decoded = work / "decoded.wav"
        # Force an audio demuxer, disallow network protocols and bound decoded duration.
        command = [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-y", "-threads", "1", "-protocol_whitelist", "file,pipe",
                   "-f", FORMATS[source.suffix], "-i", str(source), "-t", "1801", "-vn", "-ac", "1", "-ar", str(RATE), str(decoded)]
        try:
            subprocess.run(command, check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except subprocess.SubprocessError as error:
            raise MaterialError("有音频无法解码，请将素材转换为 WAV 或 MP3 后重试") from error
        wave, sr = sf.read(decoded, dtype="float32")
        raw_seconds += len(wave) / sr
        if raw_seconds > 1800:
            raise MaterialError("音频总时长超过 30 分钟，请减少素材后重试")
        if not np.isfinite(wave).all():
            raise MaterialError("音频包含无效采样值")
        spans = get_speech_timestamps(torch.from_numpy(wave), vad, sampling_rate=RATE, speech_pad_ms=100)
        # Nonoverlapping 3-10 second windows preserve original timing and pause context.
        count = max(1, math.ceil(len(wave) / (10 * RATE)))
        offset = 0
        for segment in np.array_split(wave, count):
            start = offset
            end = start + len(segment)
            offset = end
            speech = sum(max(0, min(end,s["end"])-max(start,s["start"])) for s in spans)
            if len(segment) < 3*RATE or speech < len(segment)*.5:
                continue
            if np.sqrt(np.mean(segment**2)) < .005 or np.mean(np.abs(segment) >= .999) > .005:
                continue
            uid = f"clip_{len(records):05d}"
            destination = wavs / f"{uid}.wav"
            sf.write(destination, segment, RATE, subtype="PCM_16")
            checksum = sha(destination)
            if checksum in seen:
                destination.unlink()
                continue
            seen.add(checksum)
            speech_seconds += speech / RATE
            records.append({"id":uid,"file_slot":file["slot"],"start":start/RATE,"seconds":len(segment)/RATE,"sha256":checksum})
    (work / "decoded.wav").unlink(missing_ok=True)
    if speech_seconds < 180 or len(records) < 24:
        raise MaterialError(f"可用语音不足 3 分钟（检测到 {round(speech_seconds)} 秒），请增加干净的单人说话素材")
    candidates = [r["id"] for r in records]
    random.Random(666).shuffle(candidates)
    registration = candidates[:1]
    n_validation = min(10, max(3, len(candidates)//12))
    splits = {"registration":registration,"validation":sorted(candidates[1:1+n_validation]),"train":sorted(candidates[1+n_validation:])}
    protocol = {"model":"120ms", "splits":splits,"raw_seconds":raw_seconds,"speech_seconds":speech_seconds,
                "utterances":records,"split_policy":"Nonoverlapping clip/hash disjoint; not recording-session disjoint",
                "vad":"silero-vad 6.2.0 ONNX, >=50% speech, 3-10s clips", "completed":False}
    write_json(data / "protocol.json", protocol)
    return data, protocol


def features(work, data, protocol):
    import numpy as np
    stage(work, "提取音色与内容特征")
    commands = [ROOT / "trainer/extract_xvector_runtime.py", ROOT / "third_party/MeanVC2/preprocess/extract_mel.py",
                ROOT / "third_party/MeanVC2/preprocess/extract_bn_160ms.py"]
    for script, directory in zip(commands, ["xvectors","mels","bns"]):
        subprocess.run([sys.executable,"-u",str(script),"--input_dir",str(data/"wavs"),"--output_dir",str(data/directory)],check=True)
    for split, ids in protocol["splits"].items():
        lines = []
        for uid in ids:
            paths = [data/name/f"{uid}.npy" for name in ["bns","mels","xvectors"]]
            for path, dim in zip(paths,[256,80,256]):
                values = np.load(path, allow_pickle=False)
                if not np.isfinite(values).all() or values.shape[-1] != dim:
                    raise RuntimeError("Invalid extracted features")
            lines.append("|".join([uid,*map(str,paths)]))
        (data/f"{split}.list").write_text("\n".join(lines)+"\n")
    embedding = np.load(data/"xvectors"/f"{protocol['splits']['registration'][0]}.npy",allow_pickle=False).reshape(1,256)
    np.save(work/"registration.npy",embedding)
    protocol["completed"] = True
    write_json(data/"protocol.json",protocol)


def voice_pack_filename(name):
    replacements = str.maketrans({character: "_" for character in '<>:"/\\|?*'})
    stem = name.strip().translate(replacements).strip(" .") or "voice"
    device = stem.partition(".")[0].rstrip().upper()
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", device):
        stem = f"_{stem}"
    return f"{stem}.rekoevoice"


def export(work, job, training):
    import numpy as np
    import onnx
    import onnxruntime as ort
    import torch
    from runtime.common import import_run_rt
    from runtime.export_onnx import DiTForONNX
    output = work / voice_pack_filename(job["name"])
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Voice pack already exists: {output}")
    stage(work,"导出并校验音色包")
    torch.set_num_threads(1)
    torch.set_grad_enabled(False)
    torch.manual_seed(42)
    checkpoint = work/"training/selected.safetensors"
    rt = import_run_rt()
    dit = rt._load_vc_model(str(ROOT/"third_party/MeanVC2/src/config/config_120ms_40ms.json"),str(checkpoint),"cpu").eval()
    from src.dit_modules import RMSNorm
    for module in dit.modules():
        if isinstance(module,RMSNorm):
            module.native_rms_norm = False
    spks = torch.from_numpy(np.load(work/"registration.npy",allow_pickle=False))
    gtm_k,gtm_v = dit.gtm(spks)
    target = work/"pack"
    target.mkdir()
    for name,value in [("spks",spks),("gtm_k",gtm_k),("gtm_v",gtm_v)]:
        value.numpy().astype("<f4").tofile(target/f"{name}.f32")
    inputs = ["x","t","r","cond","spks","gtm_k","gtm_v","offset"]+[f"kv_in_{i}" for i in range(8)]
    outputs = ["u"]+[f"kv_out_{i}" for i in range(8)]
    values = (torch.randn(1,16,80),torch.ones(1),torch.full((1,),.5),torch.randn(1,16,256),spks,gtm_k,gtm_v,torch.tensor(24),
              *[torch.zeros(1,2,12,64) for _ in range(8)])
    wrapper = DiTForONNX(dit).eval()
    torch.onnx.export(wrapper,values,str(target/"dit.onnx"),input_names=inputs,output_names=outputs,
                      dynamic_axes={"x":{1:"frames"},"cond":{1:"frames"},**{n:{2:f"cache_{n}"} for n in inputs[8:]+outputs[1:]}},opset_version=17,dynamo=False)
    onnx.checker.check_model(str(target/"dit.onnx"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    session = ort.InferenceSession(str(target/"dit.onnx"),options,providers=["CPUExecutionProvider"])
    max_errors = []
    for length in [12,16,20]:
        trial = list(values)
        trial[0],trial[3] = torch.randn(1,length,80),torch.randn(1,length,256)
        expected = wrapper(*trial)
        actual = session.run(None,{n:v.numpy() for n,v in zip(inputs,trial)})
        for index,(left,right) in enumerate(zip(expected,actual)):
            # The Android engine owns dynamic KV truncation (36/36/24/24 frames).
            # Python's shape-dependent branch is fixed by the legacy ONNX tracer.
            if index:
                limit = 36 if index <= 4 else 24
                right = right[:,:,-limit:,:]
            assert np.isfinite(right).all()
            np.testing.assert_allclose(right,left.numpy(),atol=2e-4,rtol=2e-4)
            max_errors.append(float(np.max(np.abs(right-left.numpy()))))
    baseline = json.loads((ROOT/"mobile/shared-models.json").read_text())
    shared = {n:baseline["assets"][n]["sha256"] for n in ["asr.onnx","vocos.onnx","mel_matrix.f32"]}
    for filename,expected in shared.items():
        assert sha(ROOT/"mobile/app/src/main/assets/shared"/filename) == expected
    manifest = {"format_version":1,"id":f"custom-{job['id']}","name":job["name"],"engine":ENGINE,
                "shared_assets":shared,"assets":{n:{"bytes":(target/n).stat().st_size,"sha256":sha(target/n)} for n in ASSETS},
                "provenance":{"checkpoint_sha256":sha(checkpoint),"registration_sha256":sha(work/"registration.npy"),
                              "training_step":training["best_step"],"selection":"Lowest held-out EMA loss; step zero included",
                              "upstream_commit":baseline["upstream_commit"],"gtm":"Recomputed with selected weights"}}
    write_json(target/"manifest.json",manifest)
    temporary = target / "archive.tmp"
    with zipfile.ZipFile(temporary,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for name in ["manifest.json",*ASSETS]:
            archive.write(target/name,name)
    temporary.replace(output)
    write_json(work/"result.json",{"filename":output.name,"sha256":sha(output),"bytes":output.stat().st_size,"manifest":manifest,
                                  "onnx_max_abs_error":max(max_errors),"selected_step":training["best_step"]})
    stage(work,"音色包已生成")
    print(output, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work",type=Path)
    parser.add_argument("--input",type=Path,help="Local audio directory; creates a fresh work directory")
    parser.add_argument("--name",help="Target voice display name; required with --input")
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--export-only",action="store_true",help="Revalidate/export an existing completed training run")
    args = parser.parse_args()
    if args.input and (not args.work or not args.name or args.check or args.export_only):
        parser.error("--input requires --work and --name, without --check or --export-only")
    if args.name and not args.input:
        parser.error("--name requires --input")
    if args.check:
        import torch
        import onnx
        import onnxruntime
        from imageio_ffmpeg import get_ffmpeg_exe
        from silero_vad import load_silero_vad
        assert torch.cuda.is_available(), "A CUDA GPU is required"
        load_silero_vad(onnx=True)
        subprocess.run([get_ffmpeg_exe(),"-version"],check=True,stdout=subprocess.DEVNULL)
        for name in ["fastu2pp_160ms.pt","meanvc2_120ms_40ms.safetensors","wavlm_large_finetune.pth","wavlm_large_cfg.pt"]:
            assert (ROOT/"models"/name).is_file(), name
        assert (ROOT/"third_party/MeanVC2/preprocess/ckpts/fastu2pp_160ms.pt").is_file()
        baseline = json.loads((ROOT/"mobile/shared-models.json").read_text())
        for name in ["asr.onnx","vocos.onnx","mel_matrix.f32"]:
            assert sha(ROOT/"mobile/app/src/main/assets/shared"/name) == baseline["assets"][name]["sha256"]
        print("GPU, decoder, VAD, training weights and shared Android assets verified")
        return
    if not args.work:
        parser.error("--work or --check is required")
    work = args.work.resolve()
    if args.input:
        try:
            initialize(work, args.input.resolve(), args.name)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    job = json.loads((work/"job.json").read_text())
    if args.export_only:
        training = json.loads((work/"training/training.json").read_text())
        assert training["completed"] and training["best_step"] > 0
        if (work/"pack").exists():
            parser.error("Use a fresh export work directory; preserve the earlier attempt")
        export(work,job,training)
        return
    started = time.monotonic()
    try:
        if shutil.disk_usage(work).free < 8*1024**3:
            raise RuntimeError("Insufficient training disk space")
        data,protocol = prepare(work,job)
        features(work,data,protocol)
        stage(work,"微调模型")
        subprocess.run([sys.executable,"-u",str(ROOT/"trainer/train_corrected.py"),"--data",str(data),"--out",str(work/"training"),
                        "--model","120ms","--epochs","80","--batch-size","8","--max-len","960","--warmup-steps","100",
                        "--checkpoint-interval","200","--learning-rate","5e-5"],check=True)
        training = json.loads((work/"training/training.json").read_text())
        assert training["completed"] and training["zero_step_roundtrip"]["bitwise_identical"]
        if training["best_step"] == 0:
            raise MaterialError("本次微调未优于基础模型，请提供更干净、更丰富的目标说话人素材后重试")
        export(work,job,training)
        write_json(work/"completed.json",{"seconds":time.monotonic()-started,"selected_step":training["best_step"]})
    except MaterialError as error:
        write_json(work/"failure.json",{"error":str(error)})
        raise


if __name__ == "__main__":
    main()
