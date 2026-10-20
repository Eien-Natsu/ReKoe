"""Build the self-contained Android APK using the local pinned toolchain."""
import os
from pathlib import Path
import subprocess
import argparse

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--java-home", type=Path, default=os.environ.get("JAVA_HOME"))
    ap.add_argument("--test", action="store_true", help="Run JVM unit tests before building")
    args = ap.parse_args()
    if args.java_home is None:
        ap.error("Set JAVA_HOME or pass --java-home")
    subprocess.run(["python3", str(ROOT / "mobile/tools/prepare_input_model.py")], check=True)
    subprocess.run(["python3", str(ROOT / "tools/check_repository.py"), "--assets"], check=True)
    tools = ROOT / "mobile/.tools"
    env = {**os.environ, "JAVA_HOME": str(args.java_home.resolve()), "ANDROID_HOME": str(tools / "sdk"),
           "GRADLE_USER_HOME": str(tools / "gradle-cache"), "PATH": str(args.java_home / "bin") + ":" + os.environ["PATH"]}
    tasks = ["testDebugUnitTest", "assembleDebug"] if args.test else ["assembleDebug"]
    subprocess.run([str(tools / "gradle-8.11.1/bin/gradle"), "--no-daemon", "--console=plain", *tasks], cwd=ROOT / "mobile", env=env, check=True)
    print(ROOT / "mobile/app/build/outputs/apk/debug/app-debug.apk")


if __name__ == "__main__":
    main()
