"""Exercise continuous playback and optional recording on the actual microphone path."""
import argparse
import base64
import json
from pathlib import Path
import subprocess
import time
import xml.etree.ElementTree as ET
import re
import os
import atexit

import soundfile as sf
import numpy as np
from device import ROOT, WIN_ADB, PACKAGE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adb", default=WIN_ADB)
    ap.add_argument("--serial", required=True)
    ap.add_argument("--voice-id")
    ap.add_argument("--record", choices=["on", "off", "toggle"], default="off")
    ap.add_argument("--expect-output-type", type=int, help="Expected Android AudioDeviceInfo output type")
    ap.add_argument("--output-label", help="Select this output before starting conversion")
    ap.add_argument("--switch-output", action="append", default=[], help="Switch to an output while converting; repeat for multiple switches")
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    ap.add_argument("--report", type=Path, default=ROOT / "mobile/traces/live_validation.json")
    ap.add_argument("--out", type=Path, default=ROOT / "mobile/traces/voicepacks/live")
    args = ap.parse_args()
    if args.java_home is None:
        ap.error("Set JAVA_HOME or pass --java-home")
    base = [args.adb, "-s", args.serial]
    def adb(*cmd, **kw): return subprocess.run([*base, *cmd], check=kw.pop("check", True), **kw)
    recording_active = False
    def cleanup():
        if recording_active:
            subprocess.run([*base, "shell", "am", "force-stop", PACKAGE], capture_output=True)
    atexit.register(cleanup)
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    # Query live controls with idle waiting disabled for the level meter.
    tools = ROOT / "mobile/.tools"
    classes = tools / "live-controls-classes"
    classes.mkdir(exist_ok=True)
    platform = tools / "sdk/platforms/android-35"
    classpath = ":".join(str(platform / name) for name in ["android.jar", "uiautomator.jar", "optional/android.test.base.jar"])
    subprocess.run([str(args.java_home / "bin/javac"), "--release", "8", "-cp", classpath,
                    "-d", str(classes), str(ROOT / "mobile/tools/LiveControls.java")], check=True)
    jar = tools / "live-controls-classes.jar"
    subprocess.run([str(args.java_home / "bin/jar"), "cf", str(jar), "-C", str(classes), "."], check=True)
    dex = tools / "live-controls.jar"
    subprocess.run([str(tools / "sdk/build-tools/35.0.0/d8"), "--min-api", "28", "--lib", str(platform / "android.jar"),
                    "--output", str(dex), str(jar)], env={**os.environ, "JAVA_HOME": str(args.java_home),
                    "PATH": str(args.java_home / "bin") + ":" + os.environ["PATH"]}, check=True)
    host = subprocess.check_output(["wslpath", "-w", str(dex)], text=True).strip() if args.adb.endswith(".exe") else str(dex)
    adb("push", host, "/data/local/tmp/live-controls.jar", capture_output=True)
    def screen(name):
        data = adb("exec-out", "screencap", "-p", capture_output=True).stdout
        (folder / f"{name}.png").write_bytes(data)
    def ui():
        result = adb("shell", "uiautomator", "dump", "/sdcard/rekoe-smoke-ui.xml", capture_output=True, timeout=15)
        if b"dumped to" not in result.stdout:
            raise RuntimeError("UI hierarchy unavailable")
        return ET.fromstring(adb("exec-out", "cat", "/sdcard/rekoe-smoke-ui.xml", capture_output=True).stdout)
    def tap(node):
        bounds = [int(n) for n in re.findall(r"\d+", node.attrib["bounds"])]
        adb("shell", "input", "tap", str((bounds[0] + bounds[2]) // 2), str((bounds[1] + bounds[3]) // 2))
    def recordings():
        names = adb("exec-out", "run-as", PACKAGE, "ls", "files", capture_output=True).stdout.decode().splitlines()
        return {name for name in names if name.startswith("voice-") and name.endswith(".wav")}
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard", capture_output=True)
    adb("shell", "cmd", "statusbar", "collapse", capture_output=True)
    adb("shell", "am", "start", "-W", "-f", "0x14000000", "-n", PACKAGE + "/.MainActivity", capture_output=True)
    for _ in range(15):
        tree = ui()
        button = next((n for n in tree.iter("node") if n.get("text") == "开始变声"), None)
        if button is not None and button.get("enabled") == "true": break
        if button is None: adb("shell", "input", "swipe", "700", "1600", "700", "1000", "300")
        time.sleep(1)
    else: raise RuntimeError("App did not reach ready state")
    assert not any(n.get("text") == "实时监听" for n in tree.iter("node")), "Playback must not be optional"
    record = next(n for n in tree.iter("node") if n.get("text") == "录音")
    assert record.get("enabled") == "true" and record.get("checked") == "false", "Recording must default to off"
    if args.record == "on":
        tap(record)
    if args.output_label:
        tap(next(n for n in tree.iter("node") if n.get("content-desc") == "选择输出设备"))
        options = ui()
        tap(next(n for n in options.iter("node") if n.get("text") == args.output_label
                 and n.get("class") == "android.widget.CheckedTextView"))
    before = recordings()
    adb("shell", "pm", "grant", PACKAGE, "android.permission.RECORD_AUDIO", capture_output=True)
    screen("ready")
    adb("shell", "run-as", PACKAGE, "rm", "-f", "files/live_session.json", capture_output=True)
    tap(button)
    recording_active = True
    time.sleep(2)
    switches = ["-e", "output_count", str(len(args.switch_output))]
    def encoded(label):
        return base64.urlsafe_b64encode(label.encode("utf-8")).decode("ascii")
    if args.output_label:
        switches += ["-e", "initial_output", encoded(args.output_label)]
    for index, label in enumerate(args.switch_output):
        switches += ["-e", "output_" + str(index), encoded(label)]
    result = adb("shell", "uiautomator", "runtest", "/data/local/tmp/live-controls.jar", "-c", "org.eien.probe.LiveControls",
                 "-e", "recording_mode", args.record, *switches, capture_output=True, check=False,
                 timeout=35 + 15 * len(args.switch_output))
    (folder / "live_controls.txt").write_bytes(result.stdout + result.stderr)
    result.check_returncode()
    assert b"OK (1 test)" in result.stdout and b"FAILURES" not in result.stdout, result.stdout.decode(errors="replace")
    time.sleep(15)
    screen("running")
    result = adb("shell", "uiautomator", "runtest", "/data/local/tmp/live-controls.jar", "-c", "org.eien.probe.LiveControls",
                 "-e", "action", "stop", capture_output=True, timeout=20)
    assert b"OK (1 test)" in result.stdout and b"FAILURES" not in result.stdout, result.stdout.decode(errors="replace")
    recording_active = False
    time.sleep(3)
    adb("shell", "input", "swipe", "700", "800", "700", "1800", "300")
    adb("shell", "input", "swipe", "700", "800", "700", "1800", "300")
    screen("stopped")
    data = json.loads(adb("exec-out", "run-as", PACKAGE, "cat", "files/live_session.json", capture_output=True).stdout)
    assert data["failure"] is None, data
    assert data["recording_error"] is None, data
    assert data["output_samples"] > 16000 * 5, data
    assert data["output_device_type"] != 0, "No playback route observed"
    if args.expect_output_type is not None:
        assert data["output_device_type"] == args.expect_output_type, data
    if args.switch_output or args.output_label:
        final = args.switch_output[-1] if args.switch_output else args.output_label
        if final == "系统默认":
            assert data["preferred_output_device_id"] == 0, data
        else:
            assert data["preferred_output_device_id"] == data["output_device_id"] != 0, data
        data["output_selection_before_start"] = args.output_label
        data["live_output_switches"] = args.switch_output
    after = recordings()
    assert before <= after and after - before == set(data["recordings"]), "Unexpected recording files created or removed"
    expected = {"off": 0, "on": 1, "toggle": 2}[args.record]
    assert len(data["recordings"]) == expected, data
    waves = []
    for index, name in enumerate(data["recordings"]):
        raw = adb("exec-out", "run-as", PACKAGE, "cat", "files/" + name, capture_output=True).stdout
        wav = folder / f"recording-{index}.wav"; wav.write_bytes(raw)
        wave, rate = sf.read(wav)
        assert rate == 16000 and wave.ndim == 1 and np.isfinite(wave).all() and len(wave) > 0
        waves.append(wave)
    assert sum(len(wave) for wave in waves) == data["recorded_samples"], data
    if args.record == "off":
        assert data["recording"] is None and data["recorded_samples"] == 0, data
    else:
        assert data["recording"] == data["recordings"][-1], data
        if args.record == "on":
            assert data["recorded_samples"] == data["output_samples"], data
        else:
            assert 0 < data["recorded_samples"] < data["output_samples"], data
        wave = np.concatenate(waves)
        data["recording_peak"] = float(np.max(np.abs(wave)))
        data["recording_rms"] = float(np.sqrt(np.mean(wave**2)))
    stopped = ui()
    record = next(n for n in stopped.iter("node") if n.get("text") == "录音")
    assert record.get("checked") == "false", "Recording remained enabled for the next session"
    assert any(n.get("text") == ("已停止 · 录音已保存" if expected else "已停止") for n in stopped.iter("node"))
    if args.voice_id:
        assert data["voice_id"] == args.voice_id, data
    data["duration_seconds"] = data["output_samples"] / 16000
    data["voice_controls_disabled_while_running"] = True
    args.report.write_text(json.dumps(data, indent=2))
    print(json.dumps(data, indent=2), flush=True)


if __name__ == "__main__": main()
