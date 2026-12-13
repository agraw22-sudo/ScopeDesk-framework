"""Build an unsigned, portable Windows x64 package, including its Python runtime.

Run with Python 3.12 and pip on Linux or Windows. Native Windows smoke tests
are still required. The launcher comes from pip's vendored distlib.
"""
import argparse
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import urllib.request
import zipfile

VERSION = "0.9"
RUNTIME = "3.12.10"
ROOT = Path(__file__).resolve().parents[1]


def build(runtime_zip, dependencies, output):
    import pip._vendor.distlib as distlib

    with TemporaryDirectory() as directory:
        package = Path(directory) / "ScopeDesk"
        package.mkdir()
        with zipfile.ZipFile(runtime_zip) as archive:
            archive.extractall(package)
        shutil.copytree(dependencies, package / "Lib")
        shutil.copytree(ROOT / "scopedesk", package / "Lib" / "scopedesk",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (package / "python312._pth").write_text("python312.zip\n.\nLib\nimport site\n", encoding="ascii")
        launcher = Path(distlib.__file__).with_name("t64.exe").read_bytes()
        if "<launcher_dir>".encode("utf-16le") not in launcher:
            raise RuntimeError("This distlib launcher lacks relative interpreter support")
        payload = BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("__main__.py", '''import sys
from scopedesk.__main__ import main
if not any(option in sys.argv for option in ("--tui", "--console", "--practice", "--version", "--doctor", "--help", "-h")):
    sys.argv.append("--tui")
main()
''')
        (package / "ScopeDesk.exe").write_bytes(launcher + b'#!"<launcher_dir>\\python.exe"\n' + payload.getvalue())
        shutil.copy(ROOT / "LICENSE", package / "ScopeDesk-LICENSE.txt")
        shutil.copy(ROOT / "README.md", package / "README.md")
        shutil.copy(ROOT / "TESTED.md", package / "TESTED.md")
        shutil.copy(ROOT / "tools" / "install-portable.ps1", package / "Install.ps1")
        license_path = Path(distlib.__file__).with_name("LICENSE.txt")
        if not license_path.exists():
            raise RuntimeError("Missing distlib license")
        shutil.copy(license_path, package / "Launcher-LICENSE.txt")
        (package / "Start.cmd").write_text('@echo off\r\n"%~dp0ScopeDesk.exe" %*\r\nif errorlevel 1 pause\r\n', encoding="ascii")
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(package.rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts:
                    archive.write(file, file.relative_to(package.parent))
    print(output.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-zip", type=Path)
    parser.add_argument("--dependencies", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / ("ScopeDesk-" + VERSION + "-Windows.zip"))
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        work = Path(directory)
        runtime = args.runtime_zip or work / "python.zip"
        deps = args.dependencies or work / "Lib"
        if not args.runtime_zip:
            urllib.request.urlretrieve("https://www.python.org/ftp/python/" + RUNTIME + "/python-" + RUNTIME + "-embed-amd64.zip", runtime)
        if not args.dependencies:
            subprocess.run([sys.executable, "-m", "pip", "install", "--target", str(deps), "--platform", "win_amd64",
                "--python-version", "3.12", "--implementation", "cp", "--only-binary=:all:", "--no-compile",
                "textual>=8.2,<9", "rich>=13", "reportlab>=4", "cryptography>=43", "pypdf>=6.10,<7", "cvss>=3.4,<4", "colorama", "pywin32-ctypes>=0.2.3,<1"], check=True)
        build(runtime, deps, args.output)


if __name__ == "__main__":
    main()
