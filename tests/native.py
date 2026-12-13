"""Compare compiled Linux executables with CPython on the repository examples."""

from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    if sys.platform != "linux" or platform.machine() != "x86_64" or not shutil.which("cc"):
        sys.exit("Native checks require x86-64 Linux and a C compiler named cc.")
    with TemporaryDirectory() as folder:
        for sample in sorted((ROOT / "examples").glob("*.py")):
            asm = Path(folder, sample.stem + ".s")
            binary = Path(folder, sample.stem)
            subprocess.run([sys.executable, ROOT / "run.py", sample, "-o", asm], check=True)
            subprocess.run(["cc", asm, "-o", binary], check=True, timeout=30)
            reference = subprocess.check_output([sys.executable, "-I", "-S", sample], timeout=10)
            result = subprocess.check_output([binary], timeout=10)
            if result != reference:
                sys.exit(f"{sample.name}: got {result!r}, expected {reference!r}")
            print("PASS", sample.name)


if __name__ == "__main__":
    main()
