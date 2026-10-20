"""Replay local recordings through the accepted input gate."""
import argparse
from dataclasses import asdict
import html
import importlib.metadata
import json
import hashlib
from pathlib import Path
import time

import numpy as np
import soundfile as sf

from runtime.input_gate import RATE, FRAME, GateConfig, replay, Silero
from tools.audio import load_audio, sha

ROOT = Path(__file__).resolve().parents[1]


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
            name = "非语音静音"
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
    (out / "index.html").write_text(content.replace("SECTIONS", ''.join(sections)).replace("PLOTS", plots)
                                   .replace("MANIFEST", report["manifest_sha256"]), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--inputs", type=Path, nargs="+")
    source.add_argument("--manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--channel", type=int)
    parser.add_argument("--open", dest="open_threshold", type=float, default=.5)
    parser.add_argument("--close", dest="close_threshold", type=float, default=.35)
    parser.add_argument("--pre-roll-ms", type=float, default=64)
    parser.add_argument("--hold-ms", type=float, default=96)
    parser.add_argument("--fade-ms", type=float, default=5)
    args = parser.parse_args()
    config = GateConfig(args.open_threshold, args.close_threshold, args.pre_roll_ms, args.hold_ms, args.fade_ms)
    if args.inputs:
        rows = [{"id": f"recording_{i:02d}", "label": path.name, "audio": str(path.resolve()),
                 "sha256": sha(path)} for i, path in enumerate(args.inputs)]
        base = Path(".")
    else:
        manifest = json.loads(args.manifest.read_text())
        if manifest.get("schema_version") != 1 or not manifest.get("recordings"):
            parser.error("Expected schema_version 1 and nonempty recordings")
        rows, base = manifest["recordings"], args.manifest.parent
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids) or any(not uid or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in uid) for uid in ids):
        parser.error("Recording IDs must be unique ASCII letters/digits/underscore/hyphen")
    fingerprint = hashlib.sha256(json.dumps({"sources": [(r["id"], r["sha256"]) for r in rows],
        "config": asdict(config), "channel": args.channel, "reference": sha(ROOT/"runtime/input_gate.py"),
        "model": sha(ROOT/"mobile/input-model.json")}, sort_keys=True).encode()).hexdigest()
    args.out.mkdir(parents=True, exist_ok=False)
    report = {"schema_version": 1, "completed": False, "rate": RATE, "gate_config": asdict(config),
              "manifest_sha256": fingerprint, "recordings": [],
              "packages": {p: importlib.metadata.version(p) for p in ["numpy", "scipy", "soundfile"]}}
    prepared = {"schema_version": 1, "recordings": []}
    for row in rows:
        path = (base/row["audio"]).resolve()
        if sha(path) != row["sha256"]:
            raise ValueError(f"Source checksum mismatch: {row['id']}")
        wave, source_rate, channels, selected = load_audio(path, args.channel)
        detector = Silero()
        started = time.perf_counter()
        kept, removed, gain, scores = replay(wave, detector, config)
        elapsed = time.perf_counter()-started
        folder = args.out/row["id"]
        folder.mkdir()
        sf.write(folder/"input.wav", wave, RATE, subtype="FLOAT")
        prepared["recordings"].append({"id": row["id"], "label": row.get("label", row["id"]),
            "audio": str((folder/"input.wav").relative_to(args.out)), "sha256": sha(folder/"input.wav"),
            "provenance": {"source": str(path), "source_sha256": row["sha256"]}})
        save_outputs(folder/"silero", wave, kept, removed, gain)
        (folder/"silero/scores.json").write_text(json.dumps({"frame_hop_ms": FRAME/RATE*1000, "scores": scores})+"\n")
        report["recordings"].append({"id": row["id"], "label": row.get("label", row["id"]),
            "source": str(path), "source_sha256": row["sha256"], "source_rate": source_rate,
            "source_channels": channels, "selected_channel": selected, "seconds": len(wave)/RATE,
            "waveform": [[float(p.min()), float(p.max())] for p in np.array_split(wave, min(1000, len(wave)))],
            "results": {"silero": {"processing_seconds": elapsed, "rtf": elapsed/(len(wave)/RATE),
                                   "fully_muted_fraction": float(np.mean(gain == 0)), "metadata": detector.metadata}}})
        (args.out/"report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
        print(f"{row['id']}: done", flush=True)
    (args.out/"manifest.json").write_text(json.dumps(prepared, indent=2)+"\n")
    report["completed"] = True
    (args.out/"report.json").write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    listening_page(args.out, report)
    print(args.out/"index.html", flush=True)


if __name__ == "__main__":
    main()
