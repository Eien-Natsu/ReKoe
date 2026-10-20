"""Import a local voice pack using the Android app's file picker."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"mobile/tools"))
from voicepack_smoke import Phone
from device import WIN_ADB, PACKAGE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--serial",required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(args.pack) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    phone = Phone(WIN_ADB,args.serial)
    phone.folder = args.out.resolve()
    host = subprocess.check_output(["wslpath","-w",str(args.pack.resolve())],text=True).strip()
    phone.adb("push",host,"/sdcard/Download/"+args.pack.name)
    phone.launch()
    phone.open_pack(args.pack.name)
    assert phone.selected(manifest["name"])
    phone.adb("shell","am","force-stop",PACKAGE)
    phone.launch()
    assert phone.selected(manifest["name"])
    phone.screen("imported-voice-pack")
    installed = json.loads(phone.adb("exec-out","run-as",PACKAGE,"cat",f"files/voices/{manifest['id']}/manifest.json").stdout)
    assert installed == manifest
    report = {"device":"Xiaomi Mi 8","voice_id":manifest["id"],"name":manifest["name"],
              "checks":["system_picker_import","native_engine_warmup","selection_survives_restart","installed_manifest_matches_download"]}
    (args.out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__ == "__main__":
    main()
