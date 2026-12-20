"""Build the self-contained Android APK using the local pinned toolchain."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import argparse

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    ap.add_argument("--test", action="store_true", help="Run JVM unit tests before building")
    ap.add_argument("--builtin-voices", action="store_true", help="Include the pinned release voice packs")
    args = ap.parse_args()
    if args.java_home is None:
        ap.error("Set JAVA_HOME or pass --java-home")
    tools = ROOT / "mobile/.tools"
    if args.builtin_voices:
        manifest = ROOT / "mobile/builtin-voices.json"
        folder = tools / "builtin-voice-assets/builtin-voices"
        downloads = ROOT / "mobile/releases"
        folder.mkdir(parents=True, exist_ok=True)
        for voice in json.loads(manifest.read_text(encoding="utf-8"))["voices"]:
            source = downloads / voice["file"]
            if not source.is_file():
                source = downloads / f"{voice['id'].removeprefix('custom-')}.rekoevoice"
                if not source.is_file():
                    ap.error(f"Missing built-in voice pack: {source}")
            shutil.copyfile(source, folder / f"{voice['id']}.rekoevoice")
        shutil.copyfile(manifest, folder / "manifest.json")
    subprocess.run(["python3", str(ROOT / "mobile/tools/prepare_input_model.py")], check=True)
    builtin_check = ["--builtin-voices"] if args.builtin_voices else []
    subprocess.run(["python3", str(ROOT / "tools/check_repository.py"), "--assets", *builtin_check], check=True)
    env = {**os.environ, "JAVA_HOME": str(args.java_home.resolve()), "ANDROID_HOME": str(tools / "sdk"),
           "GRADLE_USER_HOME": str(tools / "gradle-cache"), "PATH": str(args.java_home / "bin") + ":" + os.environ["PATH"]}
    # Incremental APK packaging can leave old asset bytes in gaps between ZIP entries.
    tasks = ["clean"] if args.builtin_voices else []
    if args.test:
        tasks.append("testDebugUnitTest")
    tasks.append("assembleDebug")
    properties = ["-PbuiltinVoices"] if args.builtin_voices else []
    subprocess.run([str(tools / "gradle-8.11.1/bin/gradle"), "--no-daemon", "--console=plain", *properties, *tasks],
                   cwd=ROOT / "mobile", env=env, check=True)
    print(ROOT / "mobile/app/build/outputs/apk/debug/app-debug.apk")


if __name__ == "__main__":
    main()
