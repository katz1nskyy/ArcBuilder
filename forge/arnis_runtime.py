"""Pinned, unmodified upstream Arnis Rust CLI; binaries stay in ignored data/."""
from __future__ import annotations

import hashlib
import os
import platform
from functools import lru_cache
from pathlib import Path

import httpx

ARNIS_VERSION = "3.3.0"
ARNIS_COMMIT = "c96872e0fa21573402d1b731ea87f796e8caa1d2"
ARNIS_REPOSITORY = "https://github.com/louis-e/arnis"
WINDOWS_SHA256 = "e4f6f8c9e07e7b8b99a7ec7f5e7c9f8790a79ff9edc2b3003b18e2dd37855a78"
WINDOWS_URL = f"{ARNIS_REPOSITORY}/releases/download/v{ARNIS_VERSION}/arnis-windows.exe"
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=4)
def _verified(path: str, modified: int, size: int) -> bool:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == WINDOWS_SHA256


def runtime_binary(progress=lambda *args: None) -> Path:
    override = os.environ.get("REALITYFORGE_ARNIS_BINARY")
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError("REALITYFORGE_ARNIS_BINARY must point to an Arnis CLI executable.")
        return path
    if platform.system() != "Windows":
        name = "arnis.exe" if os.name == "nt" else "arnis"
        built = ROOT / "third_party" / "arnis" / "target" / "release" / name
        if built.is_file():
            return built
        raise RuntimeError("Build third_party/arnis with cargo build --release --no-default-features, or set REALITYFORGE_ARNIS_BINARY to the official Arnis CLI.")
    path = ROOT / "data" / "engines" / f"arnis-v{ARNIS_VERSION}" / "arnis.exe"
    if path.is_file():
        stat = path.stat()
        if _verified(str(path), stat.st_mtime_ns, stat.st_size):
            return path
        raise RuntimeError("Cached Arnis executable failed its pinned SHA-256 check. Remove that cached executable and retry.")
    progress(4, "engine", "Downloading the official Arnis Rust engine (first launch)")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".download")
    digest = hashlib.sha256()
    total = 0
    with httpx.stream("GET", WINDOWS_URL, follow_redirects=True, timeout=180) as response:
        response.raise_for_status()
        with temporary.open("wb") as stream:
            for chunk in response.iter_bytes(1024 * 1024):
                total += len(chunk)
                if total > 96 * 1024 * 1024:
                    raise RuntimeError("Arnis download exceeds the expected release size.")
                digest.update(chunk)
                stream.write(chunk)
    if digest.hexdigest() != WINDOWS_SHA256:
        raise RuntimeError("Arnis download did not match the official pinned release checksum.")
    temporary.replace(path)
    return path


def runtime_provenance(binary: Path) -> dict:
    override = bool(os.environ.get("REALITYFORGE_ARNIS_BINARY"))
    return {"name": "Arnis", "language": "Rust", "version": ARNIS_VERSION,
            "repository": ARNIS_REPOSITORY, "source_commit": ARNIS_COMMIT,
            "distribution": "custom executable" if override or platform.system() != "Windows" else "official unmodified Windows release",
            "sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "pinned_release_verified": not override and platform.system() == "Windows"}
