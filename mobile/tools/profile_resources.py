"""Profile the installed app's real microphone path without rebuilding its APK."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import statistics
import subprocess
import time
import xml.etree.ElementTree as ET

from device import PACKAGE, ROOT, WIN_ADB


class SafetyStop(RuntimeError):
    pass


def process_ticks(stat):
    fields = stat[stat.rindex(")") + 2:].split()
    return int(fields[11]) + int(fields[12]), int(fields[19])


def distribution(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return {"min": values[0], "median": statistics.median(values),
            "mean": statistics.mean(values), "max": values[-1]}


def summarize(samples):
    result = {}
    for phase in dict.fromkeys(s["phase"] for s in samples):
        rows = [s for s in samples if s["phase"] == phase]
        intervals = []
        for a, b in zip(rows, rows[1:]):
            seconds = b["uptime_s"] - a["uptime_s"]
            if seconds <= 0 or a["start_ticks"] != b["start_ticks"]:
                raise RuntimeError("Device time or process identity changed")
            intervals.append({"seconds": seconds,
                              "core_seconds": (b["cpu_ticks"] - a["cpu_ticks"]) / b["clock_ticks"]})
        cpu = (100 * sum(i["core_seconds"] for i in intervals) / sum(i["seconds"] for i in intervals)) if intervals else None
        result[phase] = {
            "sample_count": len(rows), "elapsed_s": rows[-1]["uptime_s"] - rows[0]["uptime_s"],
            "cpu_percent_one_core_100_time_weighted": cpu,
            "cpu_percent_eight_cores_100_time_weighted": cpu / 8 if cpu is not None else None,
            "cpu_percent_one_core_100_intervals": distribution([100 * i["core_seconds"] / i["seconds"] for i in intervals]),
            "rss_mib": distribution([r.get("rss_kib", 0) / 1024 for r in rows]),
            "pss_mib": distribution([r["pss_kib"] / 1024 for r in rows if r.get("pss_kib") is not None]),
            "swap_pss_mib": distribution([r["swap_pss_kib"] / 1024 for r in rows if r.get("swap_pss_kib") is not None]),
            "rss_first_last_mib": [rows[0]["rss_kib"] / 1024, rows[-1]["rss_kib"] / 1024],
            "battery_c_first_last": [rows[0]["battery_c"], rows[-1]["battery_c"]],
            "battery_c": distribution([r["battery_c"] for r in rows]),
            "cpu_sensor_max_c": distribution([r["cpu_sensor_max_c"] for r in rows]),
            "cpu_sensor_max_c_first_last": [rows[0]["cpu_sensor_max_c"], rows[-1]["cpu_sensor_max_c"]],
            "battery_level_first_last": [rows[0]["battery_level"], rows[-1]["battery_level"]],
        }
        for name, subset in [("first_minute", [r for r in rows if r["uptime_s"] - rows[0]["uptime_s"] <= 60]),
                             ("last_minute", [r for r in rows if rows[-1]["uptime_s"] - r["uptime_s"] <= 60])]:
            if len(subset) > 1:
                result[phase][name + "_cpu_percent_one_core_100"] = (
                    (subset[-1]["cpu_ticks"] - subset[0]["cpu_ticks"]) / rows[0]["clock_ticks"] /
                    (subset[-1]["uptime_s"] - subset[0]["uptime_s"]) * 100)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--adb", default=WIN_ADB)
    ap.add_argument("--serial", required=True)
    ap.add_argument("--idle-seconds", type=int, default=60)
    ap.add_argument("--warmup-seconds", type=int, default=60)
    ap.add_argument("--live-seconds", type=int, default=600)
    ap.add_argument("--post-seconds", type=int, default=30)
    ap.add_argument("--interval", type=float, default=5)
    ap.add_argument("--idle-only", action="store_true")
    ap.add_argument("--out", type=Path, default=ROOT / "mobile/traces/resources" / datetime.now().strftime("%Y%m%d_%H%M%S"))
    args = ap.parse_args()
    if min(args.idle_seconds, args.warmup_seconds, args.live_seconds, args.post_seconds) < 10 or args.interval <= 0:
        ap.error("Each phase must last at least 10 seconds; interval must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)

    def adb(*command):
        return subprocess.check_output([args.adb, "-s", args.serial, *command], text=True, stderr=subprocess.STDOUT, timeout=30).replace("\r", "")

    def shell(command):
        return adb("shell", command)

    def ui():
        shell("uiautomator dump /sdcard/resource-profile-ui.xml")
        return ET.fromstring(shell("cat /sdcard/resource-profile-ui.xml"))

    def tap(node):
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
        shell(f"input tap {(x1 + x2) // 2} {(y1 + y2) // 2}")

    original = {k: shell(f"settings get system {k}").strip() for k in
                ["screen_off_timeout", "screen_brightness", "screen_brightness_mode"]}
    samples, sessions = [], []
    active = False
    stop_button = None
    started = datetime.now(timezone.utc).isoformat()
    metadata = {"started_utc": started, "serial": args.serial, "package": PACKAGE,
                "device": {k: shell(f"getprop {k}").strip() for k in
                           ["ro.product.model", "ro.build.version.release", "ro.build.version.sdk", "ro.product.cpu.abi"]},
                "package_info": shell(f"dumpsys package {PACKAGE}"),
                "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                "original_screen_settings": original, "screen_on": True,
                "audio_input": "actual microphone; uncontrolled ambient audio; no silence bypass in engine",
                "sampling_interval_s": args.interval, "memory_sampling_interval_s": 30,
                "power_limitation": "USB charging; battery net charge is not app power; current_now inaccessible",
                "cpu_definition": "100% = one logical core busy; 800% = all eight; proc utime+stime / CLK_TCK / uptime delta",
                "recording_privacy": "Only explicitly enabled recordings are saved in app storage; no audio copied to host"}
    metadata["frequency_configuration"] = shell(
        "for c in 0 4; do for f in scaling_cur_freq scaling_min_freq scaling_max_freq cpuinfo_max_freq scaling_governor; "
        "do printf 'cpu%s %s ' $c $f; cat /sys/devices/system/cpu/cpu$c/cpufreq/$f; done; done")
    (out / "power_before.txt").write_text(shell("dumpsys power"))
    (out / "metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False))
    clock_ticks = int(shell("getconf CLK_TCK").strip())
    last_memory = -1e9

    def sample(phase):
        nonlocal last_memory
        text = shell(f"""p=$(pidof {PACKAGE}); echo PROC; run-as {PACKAGE} cat /proc/$p/stat /proc/$p/status;
echo UPTIME; cat /proc/uptime;
echo BATTERY; dumpsys battery;
echo THERMAL; for z in 1 2 3 4 7 8 9 10 65 70; do printf '%s ' $z; cat /sys/class/thermal/thermal_zone$z/temp; done;
echo FREQUENCY; for c in 0 4; do printf '%s ' $c; cat /sys/devices/system/cpu/cpu$c/cpufreq/scaling_cur_freq; done;
echo RECORDINGS; run-as {PACKAGE} sh -c 'for f in files/voice-*.wav; do stat -c "%n %s" "$f"; done'""")
        row = {"phase": phase, "host_utc": datetime.now(timezone.utc).isoformat(), "clock_ticks": clock_ticks}
        stat = text.split("PROC\n", 1)[1].splitlines()[0]
        row["cpu_ticks"], row["start_ticks"] = process_ticks(stat)
        row["pid"] = int(stat.split()[0])
        row["uptime_s"] = float(text.split("UPTIME\n")[1].split()[0])
        for key, field in [("rss_kib", "VmRSS"), ("rss_high_water_kib", "VmHWM"), ("swap_kib", "VmSwap"), ("threads", "Threads")]:
            row[key] = int(re.search(rf"^{field}:\s+(\d+)", text, re.M)[1])
        battery = text.split("BATTERY\n")[1].split("THERMAL\n")[0]
        row["battery_c"] = int(re.search(r"temperature:\s+(\d+)", battery)[1]) / 10
        row["battery_level"] = int(re.search(r"level:\s+(\d+)", battery)[1])
        row["usb_powered"] = "USB powered: true" in battery
        row["battery_voltage_mv"] = int(re.search(r"^\s*voltage:\s+(\d+)", battery, re.M)[1])
        charge = re.search(r"Charge counter:\s+(-?\d+)", battery)
        row["charge_counter_uah"] = int(charge[1]) if charge else None
        row["thermal_zone_c"] = {key: int(value) / 1000 for key, value in re.findall(r"^(\d+) (-?\d+)$", text.split("THERMAL\n")[1].split("FREQUENCY\n")[0], re.M)}
        row["cpu_sensor_max_c"] = max(row["thermal_zone_c"][str(i)] for i in [1, 2, 3, 4, 7, 8, 9, 10])
        row["frequency_khz"] = dict((k, int(v)) for k, v in re.findall(r"^(\d+) (\d+)$", text.split("FREQUENCY\n")[1].split("RECORDINGS\n")[0], re.M))
        row["recording_bytes"] = {k: int(v) for k, v in re.findall(r"^(files/voice-\S+\.wav) (\d+)$", text.split("RECORDINGS\n")[1], re.M)}
        if row["uptime_s"] - last_memory >= 29 or not samples or samples[-1]["phase"] != phase:
            mem = shell(f"dumpsys meminfo {PACKAGE}")
            (out / f"meminfo_{phase}_{len(samples):04d}.txt").write_text(mem)
            match = re.search(r"^\s*TOTAL\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)", mem, re.M)
            if not match:
                raise RuntimeError("PSS data unavailable")
            row.update(pss_kib=int(match[1]), swap_pss_kib=int(match[4]))
            last_memory = row["uptime_s"]
        (out / f"raw_{len(samples):04d}.txt").write_text(text)
        samples.append(row)
        with (out / "samples.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
        return row

    def phase(name, seconds):
        begin = time.monotonic()
        next_sample = begin
        while True:
            row = sample(name)
            elapsed = time.monotonic() - begin
            if row["battery_c"] >= 45 or row["cpu_sensor_max_c"] >= 85:
                raise SafetyStop("Safety temperature threshold reached")
            if name.startswith("live_") and row["battery_level"] <= 1:
                raise SafetyStop("Battery level reached 1%; recharge before sustained testing")
            if elapsed >= seconds:
                break
            next_sample = min(next_sample + args.interval, begin + seconds)
            time.sleep(max(0, next_sample - time.monotonic()))
        print(json.dumps({"phase_complete": name, "summary": summarize(samples)[name]}), flush=True)

    def write_report(status, reason=None):
        report = {"status": status, "stop_reason": reason, "metadata": metadata,
                  "phases": summarize(samples), "sessions": sessions,
                  "finished_utc": datetime.now(timezone.utc).isoformat(), "raw_directory": str(out),
                  "limitations": ["Not a battery drain measurement: USB charging and current sensor access denied",
                                  "Playback follows system routing; active output device is recorded per session; acoustic latency is not measured",
                                  "Run length is recorded per phase; incomplete runs do not establish ten minute endurance",
                                  "Frequency snapshots cannot alone prove thermal throttling",
                                  "Ambient microphone audio is uncontrolled; model performs full inference on all blocks",
                                  "Memory maximum is sampled; VmHWM records process RSS high-water including earlier loading"]}
        (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
        print(json.dumps({"report": str(out / 'report.json'), "status": status}), flush=True)

    try:
        shell("input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; cmd statusbar collapse")
        shell("settings put system screen_off_timeout 900000; settings put system screen_brightness_mode 0")
        shell(f"settings put system screen_brightness {original['screen_brightness']}")
        shell(f"am start -W -n {PACKAGE}/.MainActivity")
        tree = ui()
        stop_button = next((n for n in tree.iter("node") if n.get("text") == "停止变声"), None)
        if stop_button is not None:
            raise RuntimeError("User already recording; refusing to interrupt")
        button = next(n for n in tree.iter("node") if n.get("text") == "开始变声" and n.get("enabled") == "true")
        metadata["ready_ui_text"] = [n.get("text") for n in tree.iter("node") if n.get("text")]
        (out / "metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False))
        phase("idle_loaded", args.idle_seconds)
        for name, seconds in ([] if args.idle_only else [("live_initial", args.warmup_seconds), ("live_sustained", args.live_seconds)]):
            tap(button)
            active = True
            phase(name, seconds)
            tap(button)
            active = False
            time.sleep(3)
            metrics = json.loads(adb("exec-out", "run-as", PACKAGE, "cat", "files/live_session.json"))
            sessions.append({"phase": name, **metrics})
            (out / f"{name}_session.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
            if metrics.get("failure") is not None or metrics["input_samples"] / 16000 < seconds - 3:
                raise RuntimeError(f"Live session failed or ended early: {metrics}")
            print(json.dumps({"session_complete": name, "metrics": metrics}, ensure_ascii=False), flush=True)
        if not args.idle_only:
            phase("idle_after", args.post_seconds)
        (out / "power_after.txt").write_text(shell("dumpsys power"))
        write_report("complete")
    except (SafetyStop, KeyboardInterrupt) as error:
        if active:
            tap(button)
            active = False
            time.sleep(3)
            metrics = json.loads(adb("exec-out", "run-as", PACKAGE, "cat", "files/live_session.json"))
            sessions.append({"phase": samples[-1]["phase"], **metrics})
            (out / (samples[-1]["phase"] + "_session.json")).write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
        write_report("stopped_early", str(error) or "Interrupted by operator")
    finally:
        if active:
            shell(f"am force-stop {PACKAGE}")
        for key, value in original.items():
            shell(f"settings {'delete' if value == 'null' else 'put'} system {key}" + ("" if value == 'null' else f" {value}"))


if __name__ == "__main__":
    main()
