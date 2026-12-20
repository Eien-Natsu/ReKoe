"""Exercise empty state, pack import, switching and removal on an attached phone."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import xml.etree.ElementTree as ET
import zipfile
from device import ROOT, WIN_ADB, PACKAGE


class Phone:
    def __init__(self, adb, serial):
        self.base = [adb, "-s", serial]
        self.folder = ROOT / "mobile/traces/voicepack_ui"
        self.folder.mkdir(parents=True, exist_ok=True)

    def adb(self, *args, **kwargs):
        return subprocess.run([*self.base, *args], check=True, capture_output=True, **kwargs)

    def ui(self):
        self.adb("shell", "uiautomator", "dump", "/sdcard/rekoe-ui.xml", timeout=20)
        return ET.fromstring(self.adb("exec-out", "cat", "/sdcard/rekoe-ui.xml").stdout)

    def screen(self, name):
        (self.folder / f"{name}.png").write_bytes(self.adb("exec-out", "screencap", "-p").stdout)
        tree = self.ui()
        ET.ElementTree(tree).write(self.folder / f"{name}.xml", encoding="utf-8")
        return tree

    @staticmethod
    def find(tree, name):
        return next((n for n in tree.iter("node") if name in [n.get("text"), n.get("content-desc")]), None)

    def tap(self, node):
        if node is None:
            raise RuntimeError("UI control missing")
        x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
        self.adb("shell", "input", "tap", str((x1+x2)//2), str((y1+y2)//2))

    def wait(self, predicate, timeout=60):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            tree = self.ui()
            if predicate(tree):
                return tree
            time.sleep(.4)
        self.screen("timeout")
        raise RuntimeError("App did not reach expected UI state")

    def idle(self):
        return self.wait(lambda t: (n := self.find(t, "导入音色包")) is not None and n.get("enabled") == "true")

    def ready(self):
        return self.wait(lambda t: (n := self.find(t, "开始变声")) is not None and n.get("enabled") == "true")

    def empty(self):
        tree = self.idle()
        assert self.find(tree, "未添加音色") is not None
        for name in ["开始变声", "移除当前音色", "选择音色"]:
            assert self.find(tree, name).get("enabled") == "false", name
        return tree

    def selected(self, name):
        tree = self.ready()
        return any(n.get("text") == name and n.get("content-desc") == "选择音色" for n in tree.iter("node"))

    def check_installed(self, manifest):
        installed = json.loads(self.adb("exec-out", "run-as", PACKAGE, "cat",
                                        f"files/voices/{manifest['id']}/manifest.json").stdout)
        assert installed == manifest, "Installed voice manifest differs from the source pack"

    def push(self, path, name=None):
        path = Path(path).resolve()
        host = subprocess.check_output(["wslpath", "-w", str(path)], text=True).strip() if self.base[0].endswith(".exe") else str(path)
        self.adb("push", host, "/sdcard/Download/" + (name or path.name))

    def open_pack(self, filename):
        self.tap(self.find(self.idle(), "导入音色包"))
        tree = self.wait(lambda t: any("documentsui" in n.get("package", "") for n in t.iter("node")))
        list_view = next((n for n in tree.iter("node") if n.get("content-desc") in ["列表视图", "List view"]), None)
        if list_view is not None:
            self.tap(list_view)
            tree = self.ui()
        node = self.find(tree, filename)
        if node is None:
            roots = next((n for n in tree.iter("node") if n.get("content-desc") in ["显示根目录", "Show roots", "打开抽屉式导航栏", "Open navigation drawer"]), None)
            if roots is not None:
                self.tap(roots)
                tree = self.ui()
            download = next((n for n in tree.iter("node") if n.get("text") in ["下载", "下载内容", "Downloads", "Download"]), None)
            if download is not None:
                self.tap(download)
            tree = self.ui()
            # Search avoids depending on file ordering or scrolling through Downloads.
            search = next((n for n in tree.iter("node") if n.get("content-desc") in ["搜索", "Search"]), None)
            if self.find(tree, filename) is None and search is not None:
                self.tap(search)
                self.wait(lambda t: any(n.get("class") == "android.widget.EditText" for n in t.iter("node")))
                self.adb("shell", "input", "text", filename)
                self.adb("shell", "input", "keyevent", "KEYCODE_ENTER")
            tree = self.wait(lambda t: self.find(t, filename) is not None)
            node = self.find(tree, filename)
        self.tap(node)
        return self.idle()

    def switch(self, name):
        self.tap(self.find(self.ready(), "选择音色"))
        tree = self.wait(lambda t: self.find(t, name) is not None and self.find(t, "取消") is not None)
        self.tap(self.find(tree, name))
        assert self.selected(name)

    def remove(self):
        self.tap(self.find(self.ready(), "移除当前音色"))
        tree = self.wait(lambda t: self.find(t, "移除") is not None)
        self.tap(self.find(tree, "移除"))
        return self.idle()

    def launch(self):
        self.adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
        self.adb("shell", "wm", "dismiss-keyguard")
        self.adb("shell", "am", "start", "-W", "-f", "0x14000000", "-n", PACKAGE + "/.MainActivity")
        return self.idle()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=WIN_ADB)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--second-pack", type=Path)
    startup = parser.add_mutually_exclusive_group()
    startup.add_argument("--expect-empty", action="store_true")
    startup.add_argument("--expect-builtin", action="store_true")
    args = parser.parse_args()
    phone = Phone(args.adb, args.serial)
    with zipfile.ZipFile(args.pack) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for kind in ["hash", "model"]:
            target = phone.folder / f"rekoe-invalid-{kind}.zip"
            spec = json.loads(archive.read("manifest.json"))
            content = {n: archive.read(n) for n in archive.namelist() if n != "manifest.json"}
            if kind == "hash":
                value = content["spks.f32"]
                content["spks.f32"] = bytes([value[0] ^ 1]) + value[1:]
            else:
                spec["id"] = "invalid-model-test"
                content["dit.onnx"] = b"Invalid ONNX graph"
                spec["assets"]["dit.onnx"] = {"bytes": len(content["dit.onnx"]), "sha256": hashlib.sha256(content["dit.onnx"]).hexdigest()}
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
                for name, value in content.items():
                    out.writestr(name, value)
                out.writestr("manifest.json", json.dumps(spec))
            phone.push(target)
    pack_filename = "rekoe-test-a.rekoevoice"
    phone.push(args.pack, pack_filename)
    report = {}
    phone.launch()
    print("App initialized", flush=True)
    builtin = []
    if args.expect_builtin:
        builtin = json.loads((ROOT / "mobile/builtin-voices.json").read_text(encoding="utf-8"))["voices"]
        assert phone.selected(builtin[0]["name"])
        for voice in builtin[1:]:
            phone.switch(voice["name"])
        phone.adb("shell", "am", "force-stop", PACKAGE)
        phone.launch()
        assert phone.selected(builtin[-1]["name"])
        phone.switch(builtin[0]["name"])
        assert phone.find(phone.ready(), "移除当前音色").get("enabled") == "false"
        report["builtin_voices_available_and_selection_persists"] = True
        print("Built-in voice startup, switching and restart passed", flush=True)
    if args.expect_empty:
        phone.empty(); phone.screen("empty")
        phone.open_pack("rekoe-invalid-model.zip")
        phone.empty()
        report["empty_start_and_failed_first_import"] = True
        print("Empty state and failed first import passed", flush=True)
    phone.open_pack(pack_filename)
    assert phone.selected(manifest["name"])
    phone.open_pack(pack_filename)
    assert phone.selected(manifest["name"])
    report["import_and_idempotent_reimport"] = True
    print("Import and reimport passed", flush=True)
    phone.adb("shell", "am", "force-stop", PACKAGE); phone.launch()
    assert phone.selected(manifest["name"])
    report["selection_survives_restart"] = True
    phone.check_installed(manifest)
    report["installed_manifest_matches_source"] = True
    print("Restart passed", flush=True)
    for kind in ["hash", "model"]:
        tree = phone.open_pack(f"rekoe-invalid-{kind}.zip")
        assert phone.selected(manifest["name"])
        assert any(n.get("text", "").startswith("导入失败：") for n in tree.iter("node"))
    report["invalid_packs_preserve_active_voice"] = True
    print("Invalid pack recovery passed", flush=True)
    if args.second_pack:
        with zipfile.ZipFile(args.second_pack) as archive:
            second = json.loads(archive.read("manifest.json"))
        assert manifest["id"] != second["id"] and manifest["name"] != second["name"]
        legacy_filename = "rekoe-test-b.voicepack.zip"
        phone.push(args.second_pack, legacy_filename)
        phone.open_pack(legacy_filename)
        assert phone.selected(second["name"])
        phone.check_installed(second)
        phone.switch(manifest["name"]); phone.switch(second["name"])
        phone.remove()
        if builtin:
            assert phone.selected(builtin[0]["name"])
            phone.switch(manifest["name"])
        else:
            assert phone.selected(manifest["name"])
        report["switch_and_remove_active_with_fallback"] = True
        print("Voice switching and removal passed", flush=True)
    phone.remove()
    phone.adb("shell", "am", "force-stop", PACKAGE)
    phone.launch()
    if builtin:
        assert phone.selected(builtin[0]["name"])
        report["remove_last_imported_voice_falls_back_to_builtin"] = True
    else:
        phone.empty()
        report["remove_last_voice_and_restart_empty"] = True
    phone.open_pack(pack_filename)
    assert phone.selected(manifest["name"])
    report["reimport_after_empty"] = True
    names = phone.adb("shell", "run-as", PACKAGE, "ls", "-A", "files/voices").stdout.decode().split()
    assert names == [manifest["id"]], names
    report["no_partial_installs"] = True
    phone.screen("ready")
    (phone.folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
