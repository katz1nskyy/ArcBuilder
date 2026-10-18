"""Portable, standard-library-only launcher: python start.py [--port 8001]."""
from pathlib import Path
import hashlib
import os
import platform
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent


def main():
    if sys.version_info < (3, 11):
        raise SystemExit("RealityForge needs Python 3.11 or newer. Install it from python.org.")
    os.chdir(ROOT)
    # Copied virtualenvs contain paths to their original computer. Never reuse
    # someone else's: this environment belongs to the current checkout/Python.
    identity = hashlib.sha256((str(ROOT) + sys.base_prefix + str(sys.version_info[:2])).encode()).hexdigest()[:12]
    folder = ROOT / "data" / "venv" / f"{platform.system().lower()}-{identity}"
    python = folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    requirements = ROOT / "requirements.txt"
    signature = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = folder / ".realityforge-installed"
    if not python.is_file():
        print("Creating RealityForge's local Python environment…", flush=True)
        venv.EnvBuilder(with_pip=True).create(folder)
    if not marker.is_file() or marker.read_text() != signature:
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], check=True)
        marker.write_text(signature)
    try:
        return subprocess.call([str(python), "-m", "forge", "serve", *sys.argv[1:]], cwd=ROOT)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
