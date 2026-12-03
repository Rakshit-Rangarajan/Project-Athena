"""Assemble the Windows x64 offline distribution from verified dependencies."""

import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen
import shutil
import subprocess
import sys
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "dist/windows-x64"
PHI = ("https://huggingface.co/microsoft/Phi-3-mini-4k-instruct-gguf/resolve/"
       "a64113399c2f6b8ad3e11c394733a2ddadaa7f33/")
PIPER = ("https://huggingface.co/rhasspy/piper-voices/resolve/"
         "670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05/en/en_US/hifi_tts_92/medium/")
MODEL_NAME = "Phi-3-mini-4k-instruct-q4.gguf"
VOICE_NAME = "en_US-hifi_tts_92-medium.onnx"
PYTHON_NAME = "python-3.12.10-amd64.exe"
VC_NAME = "vc_redist.x64.exe"
ASSETS = {
    f"models/{MODEL_NAME}": (PHI + MODEL_NAME, "8a83c7fb9049a9b2e92266fa7ad04933bb53aa1e85136b7b30f1b8000ff2edef"),
    "models/Phi-3-LICENSE": (PHI + "LICENSE", "fa8235e5b48faca34e3ca98cf4f694ef08bd216d28b58071a1f85b1d50cb814d"),
    f"models/piper/{VOICE_NAME}": (PIPER + VOICE_NAME, "14d19c09e5b08c9416ef856fd669118f91813b0772714e3d989adbd70f05ff91"),
    f"models/piper/{VOICE_NAME}.json": (PIPER + VOICE_NAME + ".json", "e593b75cb2795f02e3094831754746d1a9a5abfeb1f05f948c8d1753874e288b"),
    "models/piper/MODEL_CARD": (PIPER + "MODEL_CARD", "62cafa98605100626d876aadcfd3dfa961cac263fa338b1fe17fe0989545e700"),
    f"dist/windows-x64/{PYTHON_NAME}": ("https://www.python.org/ftp/python/3.12.10/" + PYTHON_NAME,
                                       "67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb"),
    f"dist/windows-x64/{VC_NAME}": (
        "https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/"
        "9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe",
        "9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9",
    ),
}
SOURCE_FILES = (
    "README.md", "docs/OFFICE.md", "docs/ATHENA_ENHANCEMENT_PLAN.md", "docs/AUTONOMY_BACKLOG.md",
    "assistant_identity.json", "requirements.txt", "requirements-web.txt",
    "Install-Athena.ps1", "Start-Athena.cmd", "Start-Athena-Companion.cmd",
)


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fetch_assets():
    wheelhouse = RUNTIME / "wheels"
    wheelhouse.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--extra-index-url",
                    "https://abetlen.github.io/llama-cpp-python/whl/cpu", "--dest", str(wheelhouse),
                    "-r", str(ROOT / "requirements.txt")], check=True)
    for item, (url, expected) in ASSETS.items():
        path = ROOT / item
        if path.is_file() and digest(path) == expected:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".part")
        try:
            with urlopen(url, timeout=60) as response, temporary.open("wb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)
            if digest(temporary) != expected:
                raise ValueError(f"Checksum mismatch for {path.name}")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def package(destination):
    archive = destination.with_suffix(".zip.part")
    destination.parent.mkdir(parents=True, exist_ok=True)
    wheels = sorted((RUNTIME / "wheels").glob("*.whl"))
    if not wheels:
        raise ValueError("No dependency wheels found. Run with --fetch.")
    try:
        with ZipFile(archive, "w", compression=ZIP_STORED, allowZip64=True) as result:
            for item in SOURCE_FILES:
                result.write(ROOT / item, f"Athena-Office/{item}")
            for directory in ("app", "companion"):
                for file in sorted((ROOT / directory).glob("*")):
                    if file.suffix in (".py", ".js"):
                        result.write(file, f"Athena-Office/{directory}/{file.name}")
            checksum = []
            for item, (_, expected) in ASSETS.items():
                path = ROOT / item
                if digest(path) != expected:
                    raise ValueError(f"Checksum mismatch for {path.name}")
                packaged = item if item.startswith("models/") else f"runtime/{path.name}"
                result.write(path, f"Athena-Office/{packaged}")
                checksum.append(f"{expected}  {packaged}")
            for wheel in wheels:
                packaged = "runtime/wheels/" + wheel.name
                result.write(wheel, f"Athena-Office/{packaged}")
                checksum.append(f"{digest(wheel)}  {packaged}")
            result.writestr("Athena-Office/runtime/SHA256SUMS", "\n".join(checksum) + "\n")
        with ZipFile(archive) as result:
            if corrupted := result.testzip():
                raise ValueError(f"Archive verification failed for {corrupted}")
        archive.replace(destination)
    finally:
        archive.unlink(missing_ok=True)
    print(f"{destination} ({destination.stat().st_size:,} bytes)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="Fetch model files and a Windows x64 wheelhouse.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/Athena-Office-Windows-x64.zip")
    parser.add_argument("--installer", type=Path, metavar="ISCC.EXE",
                        help="Also build the setup executable using Inno Setup 7.")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        parser.error("Use 64-bit Windows Python 3.12 to build the package.")
    if args.fetch:
        fetch_assets()
    destination = args.output.resolve()
    package(destination)
    if args.installer:
        compiler = args.installer.resolve(strict=True)
        subprocess.run([str(compiler), f"--output-dir={destination.parent}",
                        str(ROOT / "deploy/windows/Athena-Office.iss")], check=True)


if __name__ == "__main__":
    main()
