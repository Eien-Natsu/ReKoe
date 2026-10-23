"""Verify microphone/output routing against active native audio patches."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

from device import PACKAGE, ROOT, WIN_ADB
from voicepack_smoke import Phone


def native_devices(policy, uid):
    active = {"input": set(), "output": set()}
    for direction, io, block in re.findall(r"^- (Input|Output) (\d+) dump:\n(.*?)(?=^- (?:Input|Output) \d+ dump:|\Z)",
                                            policy, re.M | re.S):
        clients = re.findall(r"Port Id:.*?UID: (\d+)(.*?)(?=\n  Client|\n AudioTrack|\n- |\Z)", block, re.S)
        if any(int(owner) == uid and "State: Active" in client for owner, client in clients):
            active[direction.lower()].add(int(io))
    devices = {"input": set(), "output": set()}
    patches = policy.split("Audio Patches:", 1)[-1].split("Audio Policy Mix:", 1)[0]
    for patch in re.split(r"\n  Patch \d+:", patches):
        source = re.search(r"\[src\s+\d+\] Mix ID \d+ I/O handle (\d+)", patch)
        sink = re.search(r"\[sink\s+\d+\] Mix ID \d+ I/O handle (\d+)", patch)
        if source and int(source[1]) in active["output"]:
            devices["output"].update(map(int, re.findall(r"\[sink\s+\d+\] Device ID (\d+)", patch)))
        if sink and int(sink[1]) in active["input"]:
            devices["input"].update(map(int, re.findall(r"\[src\s+\d+\] Device ID (\d+)", patch)))
    return devices


def active_bluetooth_names(dump):
    names = dict(re.findall(r"^\s+([0-9A-F:]{17})\s+\[[^\]]+\]\s+(.+)$", dump, re.M))
    active = {}
    for profile, block in re.findall(r"^Profile: (\w+)\n(.*?)(?=^Profile: |\Z)", dump, re.M | re.S):
        address = re.search(r"mActiveDevice: ([0-9A-F:]{17})", block)
        if address and address[1] in names: active[profile] = names[address[1]]
    return active


def active_media_playing(dump):
    profile = re.search(r"^Profile: A2dpService\n(.*?)(?=^Profile: |\Z)", dump, re.M | re.S)
    if not profile: return False
    active = re.search(r"mActiveDevice: ([0-9A-F:]{17})", profile[1])
    if not active: return False
    for address, block in re.findall(r"^  mDevice: ([0-9A-F:]{17})\n(.*?)(?=^  mDevice: |\Z)", profile[1], re.M | re.S):
        if address == active[1]: return "mIsPlaying: true" in block
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=WIN_ADB)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--input-type", type=int, default=0)
    parser.add_argument("--expect-input-type", type=int, default=0)
    parser.add_argument("--outputs", default="2,1,8,0")
    parser.add_argument("--expect-failure", default="")
    parser.add_argument("--hold-ms", type=int, default=7000)
    parser.add_argument("--out", type=Path, default=ROOT / "mobile/traces/audio-routing")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    phone = Phone(args.adb, args.serial)
    def shell(*cmd): return phone.adb("shell", *cmd, text=True).stdout
    def muted(): return re.search(r"- STREAM_MUSIC:\s+Muted: (\w+)", shell("dumpsys", "audio"))[1] == "true"
    shell("input", "keyevent", "KEYCODE_WAKEUP"); shell("wm", "dismiss-keyguard"); shell("cmd", "statusbar", "collapse")
    shell("am", "force-stop", PACKAGE)
    shell("pm", "grant", PACKAGE, "android.permission.RECORD_AUDIO")
    shell("cmd", "appops", "set", "--uid", PACKAGE, "RECORD_AUDIO", "allow")
    shell("cmd", "appops", "set", PACKAGE, "RECORD_AUDIO", "allow")
    phone.launch()
    uid = int(re.search(r"userId=(\d+)", shell("dumpsys", "package", PACKAGE))[1])
    original_mute = muted()
    process = None
    rows = []
    try:
        if not original_mute: shell("input", "keyevent", "KEYCODE_VOLUME_MUTE")
        shell("run-as", PACKAGE, "rm", "-f", "files/route_probe.json")
        with (args.out / "instrumentation.txt").open("w") as log:
            failure_args = ["-e", "expect_failure", args.expect_failure] if args.expect_failure else []
            failure_args += ["-e", "hold_ms", str(args.hold_ms)]
            failure_args += ["-e", "mute_playback", "true"]
            process = subprocess.Popen([*phone.base, "shell", "am", "instrument", "-w", "-r", *failure_args,
                                        "-e", "input_type", str(args.input_type),
                                        "-e", "expect_input_type", str(args.expect_input_type),
                                        "-e", "outputs", args.outputs, PACKAGE + "/.AudioRoutingProbe"],
                                       stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 55 + len(args.outputs.split(",")) * (15 + args.hold_ms / 1000)
            seen = set()
            while process.poll() is None and time.monotonic() < deadline:
                result = subprocess.run(
                    [*phone.base, "exec-out", "run-as", PACKAGE, "cat", "files/route_probe.json"], capture_output=True)
                try: row = json.loads(result.stdout)
                except (ValueError, UnicodeDecodeError): time.sleep(.5); continue
                if row["step"] in seen: time.sleep(.5); continue
                policy = shell("dumpsys", "media.audio_policy")
                (args.out / f"step-{row['step']}-policy.txt").write_text(policy)
                for service in ["audio", "media.audio_flinger", "bluetooth_manager"]:
                    (args.out / f"step-{row['step']}-{service}.txt").write_text(shell("dumpsys", service))
                bluetooth = active_bluetooth_names((args.out / f"step-{row['step']}-bluetooth_manager.txt").read_text())
                if row["output_device_type"] == 8:
                    row["native_media_playing"] = active_media_playing((args.out / f"step-{row['step']}-bluetooth_manager.txt").read_text())
                for direction, kind, profile in [("input", 7, "HeadsetService"), ("output", 7, "HeadsetService"),
                                                   ("output", 8, "A2dpService")]:
                    name = bluetooth.get(profile)
                    if row[direction + "_device_type"] == kind and name:
                        row["native_" + direction + "_name"] = name
                        label = row[direction + "_device"]
                        if " · " in label: assert label.endswith(" · " + name), row
                native = native_devices(policy, uid)
                row["native_input_ids"] = sorted(native["input"])
                row["native_output_ids"] = sorted(native["output"])
                rows.append(row); seen.add(row["step"])
                print(json.dumps(row, ensure_ascii=False), flush=True)
            if process.poll() is None: raise TimeoutError("Audio routing test timed out")
        output = (args.out / "instrumentation.txt").read_text()
        assert "ReKoe audio routing passed" in output, output
        completed, _ = json.JSONDecoder().raw_decode(output.split("ReKoe audio routing passed", 1)[1].lstrip())
        for row, final in zip(rows, completed):
            row.update({key: value for key, value in final.items() if key.endswith("_after")})
        assert len(rows) == len(args.outputs.split(",")), rows
        for row in rows:
            assert row["native_input_ids"] == [row["input_device_id"]], row
            assert row["native_output_ids"] == [row["output_device_id"]], row
            if row["output_device_type"] == 8 and not args.expect_failure:
                assert row["native_media_playing"], row
        (args.out / "report.json").write_text(json.dumps({"rows": rows, "expected_failure": args.expect_failure,
                                                          "passed": True}, ensure_ascii=False, indent=2) + "\n")
    finally:
        shell("am", "force-stop", PACKAGE)
        if process is not None and process.poll() is None: process.kill(); process.wait()
        phone.launch()
        if muted() != original_mute: shell("input", "keyevent", "KEYCODE_VOLUME_MUTE")
        assert muted() == original_mute


if __name__ == "__main__": main()
