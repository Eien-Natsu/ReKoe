"""Replay WAVs through two causal gates and an offline breath-only comparator."""
import argparse
from dataclasses import asdict
import html
import importlib.metadata
import json
import math
from pathlib import Path
import time

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

from .core import RATE, FRAME, GateConfig, AdaptiveEnergy, replay, offline_breath_gate, intervals, measure
from .detectors import Silero, Respiro, sha

ROOT = Path(__file__).resolve().parents[1]


def load_audio(path, channel=None):
    wave, rate = sf.read(path, dtype="float32", always_2d=True)
    if not len(wave) or not np.isfinite(wave).all():
        raise ValueError("Audio must be nonempty and finite")
    channels = wave.shape[1]
    if channels != 1 and channel is None:
        raise ValueError("Multichannel WAV requires an explicit --channel index")
    selected = 0 if channel is None else channel
    if not 0 <= selected < channels:
        raise ValueError("Selected channel does not exist")
    wave = wave[:, selected]
    if rate != RATE:
        divisor = math.gcd(rate, RATE)
        wave = resample_poly(wave, RATE//divisor, rate//divisor).astype(np.float32)
    if np.max(np.abs(wave)) > 1:
        raise ValueError("Input exceeds full scale; fix the recording instead of normalizing it silently")
    return wave, rate, channels, selected


def save_outputs(folder, wave, kept, removed, gain):
    if not (len(wave) == len(kept) == len(removed) == len(gain)):
        raise AssertionError("Output duration changed")
    if not np.isfinite(kept).all() or not np.isfinite(removed).all():
        raise AssertionError("Nonfinite output")
    np.testing.assert_allclose(kept+removed, wave, atol=1.2e-7, rtol=1e-6)
    folder.mkdir()
    for name, values in [("kept", kept), ("removed", removed)]:
        sf.write(folder / f"{name}.wav", values, RATE, subtype="FLOAT")
    np.save(folder / "gain.npy", gain)


def listening_page(out, report):
    sections = []
    for case in report["recordings"]:
        cid = case["id"]
        rows = []
        for mode, result in case["results"].items():
            name = {"energy": "自适应音量门", "silero": "Silero 流式门控", "respiro": "Respiro 离线去呼吸"}[mode]
            rows.append(f'<tr><th>{name}</th><td><audio controls preload="none" src="{cid}/{mode}/kept.wav"></audio></td>'
                        f'<td><audio controls preload="none" src="{cid}/{mode}/removed.wav"></audio></td>'
                        f'<td><div class="rating" data-key="{cid}/{mode}">'
                        '<label>讲话<select data-field="speech"><option value="">未评</option><option>完整</option><option>少量吞字</option><option>明显吞字</option></select></label>'
                        '<label>呼吸<select data-field="breath"><option value="">未评</option><option>未听到</option><option>少量残留</option><option>明显残留</option></select></label>'
                        '<textarea aria-label="备注" data-field="notes" rows="2" placeholder="备注"></textarea></div></td></tr>')
        sections.append(f'<section><h2>{html.escape(case.get("label", cid))}</h2><audio controls preload="none" src="{cid}/input.wav"></audio>'
                        f'<canvas data-case="{cid}" width="1000" height="100"></canvas>'
                        '<div class="scroll"><table><thead><tr><th>方案</th><th>保留</th><th>静掉</th><th>试听记录</th></tr></thead><tbody>'
                        + ''.join(rows) + '</tbody></table></div></section>')
    content = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReKoe 输入筛选对照</title><style>
*{box-sizing:border-box}body{margin:0;background:#f6f8f9;color:#20292d;font:15px system-ui,sans-serif;letter-spacing:0}
header,main{max-width:1100px;margin:auto;padding:24px}header{background:#fff;border-bottom:1px solid #dbe3e5}
h1{font-size:24px;margin:0}h2{font-size:17px;overflow-wrap:anywhere}section{padding:20px 0;border-bottom:1px solid #cbd7dc}
table{width:100%;border-collapse:collapse;background:#fff}th,td{text-align:left;padding:12px;border-bottom:1px solid #e4e9eb}
th{font-size:14px;font-weight:500}audio{width:100%;min-width:220px;height:40px}section>audio{max-width:500px;display:block}
.scroll{overflow-x:auto}canvas{width:100%;height:100px;display:block;margin:12px 0;background:#eaf0f2}
a{color:#13745b}small{color:#5b6971} @media(max-width:600px){header,main{padding:16px}th,td{padding:8px}}
.rating{min-width:150px;display:grid;gap:6px}label{display:flex;align-items:center;gap:8px}select,textarea,button{font:inherit;letter-spacing:0}
select,textarea{max-width:100%;border:1px solid #cbd7dc;border-radius:4px;padding:4px;background:white}textarea{width:100%}
button{background:#13745b;color:white;border:0;border-radius:4px;padding:8px 14px;cursor:pointer}
@media(max-width:600px){table,tbody,tr,th,td{display:block}thead{display:none}tr{border-bottom:1px solid #cbd7dc;padding:10px 0}
td,th{border:0}audio{min-width:0}td:nth-child(2)::before{content:'保留';display:block;margin-bottom:6px;color:#5b6971}
td:nth-child(3)::before{content:'静掉';display:block;margin-bottom:6px;color:#5b6971}th{font-weight:600}}
</style><header><h1>ReKoe 输入筛选对照</h1><p>同一段录音 · 原始 / 保留 / 静掉</p>
<small>CONTEXT全部输出按原始时间对齐，不代表设备播放延迟。</small>
<p><button id="download">下载评分</button> <span id="save-state" role="status"></span></p></header><main>SECTIONS</main>
<script id="plots" type="application/json">PLOTS</script><script>
const plots=JSON.parse(document.querySelector('#plots').textContent);
const storageKey='rekoe-gate-ratings-MANIFEST',ratings={};
try{Object.assign(ratings,JSON.parse(localStorage.getItem(storageKey)||'{}'))}catch{}
for(const row of document.querySelectorAll('.rating'))for(const field of row.querySelectorAll('[data-field]')){
field.value=ratings[row.dataset.key]?.[field.dataset.field]||'';
field.addEventListener('input',()=>{ratings[row.dataset.key]??={};ratings[row.dataset.key][field.dataset.field]=field.value;
try{localStorage.setItem(storageKey,JSON.stringify(ratings));document.querySelector('#save-state').textContent='已保存'}
catch{document.querySelector('#save-state').textContent='请下载评分保存'}})}
document.querySelector('#download').onclick=()=>{const blob=new Blob([JSON.stringify({schema_version:1,manifest_sha256:'MANIFEST',ratings},null,2)],{type:'application/json'});
const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='rekoe-input-ratings.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
document.querySelectorAll('audio').forEach(a=>a.addEventListener('play',()=>document.querySelectorAll('audio').forEach(b=>{if(b!==a)b.pause()})));
for(const c of document.querySelectorAll('canvas')){const ctx=c.getContext('2d'),v=plots[c.dataset.case];ctx.strokeStyle='#13745b';ctx.beginPath();
v.forEach((p,i)=>{const x=i*c.width/v.length;ctx.moveTo(x,50-p[0]*45);ctx.lineTo(x,50-p[1]*45)});ctx.stroke();}
</script></html>'''
    plots = json.dumps({c["id"]: c["waveform"] for c in report["recordings"]}, allow_nan=False)
    context = "Respiro 为整段离线去呼吸对照。" if any("respiro" in c["results"] for c in report["recordings"]) else ""
    (out / "index.html").write_text(content.replace("SECTIONS", ''.join(sections)).replace("PLOTS", plots)
                                   .replace("MANIFEST", report["manifest_sha256"]).replace("CONTEXT", context), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--modes", nargs="+", choices=["energy", "silero", "respiro"], default=["energy", "silero", "respiro"])
    parser.add_argument("--respiro-source", type=Path, default=ROOT / "third_party/Respiro-en")
    parser.add_argument("--channel", type=int, help="Explicit zero-based input channel; mono recordings use channel zero")
    parser.add_argument("--open", dest="open_threshold", type=float, default=.5)
    parser.add_argument("--close", dest="close_threshold", type=float, default=.35)
    parser.add_argument("--pre-roll-ms", type=float, default=64)
    parser.add_argument("--hold-ms", type=float, default=96)
    parser.add_argument("--fade-ms", type=float, default=5)
    parser.add_argument("--breath-threshold", type=float, default=.064)
    parser.add_argument("--min-breath-ms", type=float, default=200)
    args = parser.parse_args()
    config = GateConfig(args.open_threshold, args.close_threshold, args.pre_roll_ms, args.hold_ms, args.fade_ms)
    if not 0 < args.breath_threshold < 1 or not math.isfinite(args.min_breath_ms) or args.min_breath_ms < 0:
        parser.error("Invalid breath detector settings")
    manifest = json.loads(args.manifest.read_text())
    if manifest.get("schema_version") != 1 or not manifest.get("recordings"):
        parser.error("Expected schema_version 1 and nonempty recordings")
    ids = [c["id"] for c in manifest["recordings"]]
    if len(set(ids)) != len(ids) or any(not i or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in i) for i in ids):
        parser.error("Recording IDs must be unique ASCII letters/digits/underscore/hyphen")
    args.out.mkdir(parents=True, exist_ok=False)
    respiro = Respiro(args.respiro_source) if "respiro" in args.modes else None
    report = {"schema_version": 1, "completed": False, "rate": RATE, "gate_config": asdict(config),
              "manifest_sha256": sha(args.manifest), "recordings": [],
              "packages": {p: importlib.metadata.version(p) for p in ["numpy", "scipy", "soundfile"]},
              "scope": "Source audio gating only; no denoising, voice conversion or Android audio routing. Unknown annotation regions are unscored.",
              "timing": {"applies_to": ["energy", "silero"], "gate_buffer_ms": math.ceil(config.pre_roll_ms/32)*32, "detector_frame_ms": 32,
                         "buffer_plus_frame_ms": math.ceil(config.pre_roll_ms/32)*32+32,
                         "meaning": "Conservative frame-acquisition + gate-buffer budget, excludes compute and device I/O; exported WAVs are source-aligned."}}
    for row in manifest["recordings"]:
        source = (args.manifest.parent / row["audio"]).resolve()
        if sha(source) != row["sha256"]:
            raise ValueError(f"Source checksum mismatch: {row['id']}")
        wave, source_rate, channels, selected = load_audio(source, args.channel)
        segments = row.get("segments", [])
        # Validate labels even when only an offline comparator is requested.
        measure(wave, np.ones(len(wave)), segments)
        folder = args.out / row["id"]
        folder.mkdir()
        sf.write(folder / "input.wav", wave, RATE, subtype="FLOAT")
        case = {"id": row["id"], "label": row.get("label", row["id"]), "source_sha256": row["sha256"], "source_rate": source_rate,
                "source_channels": channels, "selected_channel": selected,
                "seconds": len(wave)/RATE, "segments": segments, "annotation_scope": row.get("annotation_scope", "Only explicitly labeled intervals"),
                "provenance": row.get("provenance", {}), "results": {},
                "waveform": [[float(p.min()), float(p.max())] for p in np.array_split(wave, min(1000, len(wave)))]}
        for mode in dict.fromkeys(args.modes):
            detector = Silero() if mode == "silero" else AdaptiveEnergy() if mode == "energy" else respiro
            started = time.perf_counter()
            if mode == "respiro":
                mask, probabilities, spans = detector(wave, args.breath_threshold, args.min_breath_ms)
                kept, removed, gain = offline_breath_gate(wave, mask, config.fade_ms)
            else:
                kept, removed, gain, probabilities = replay(wave, detector, config)
                spans = None
            seconds = time.perf_counter()-started
            save_outputs(folder / mode, wave, kept, removed, gain)
            result = {"streaming": mode != "respiro", "processing_seconds": seconds, "rtf": seconds/(len(wave)/RATE),
                      "timing_scope": "CPU replay incl. detector features + gate, excludes model load, file I/O and all device timing",
                      "passed_intervals": intervals(gain > .5), "fully_muted_fraction": float(np.mean(gain == 0)),
                      "metrics": measure(wave, gain, segments), "metadata": getattr(detector, "metadata", {"kind": "causal_adaptive_RMS"})}
            if mode == "respiro":
                result.update(breath_threshold=args.breath_threshold, min_breath_ms=args.min_breath_ms, detected_breaths=spans)
            (folder / mode / "scores.json").write_text(json.dumps({"frame_hop_ms": 10 if mode == "respiro" else 32,
                                                                    "scores": probabilities}, indent=2)+"\n")
            case["results"][mode] = result
            print(f"{row['id']} {mode}: replay RTF={result['rtf']:.4f}", flush=True)
        report["recordings"].append(case)
        (args.out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    report["completed"] = True
    (args.out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    listening_page(args.out, report)
    print(args.out / "index.html", flush=True)


if __name__ == "__main__":
    main()
