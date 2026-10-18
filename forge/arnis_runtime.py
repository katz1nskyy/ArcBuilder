"""Pinned, unmodified upstream Arnis Rust CLI; binaries stay in ignored data/."""
from __future__ import annotations

import hashlib
import os
import platform
import tarfile
from functools import lru_cache
from pathlib import Path

import httpx

ARNIS_VERSION = "3.3.0"
ARNIS_COMMIT = "c96872e0fa21573402d1b731ea87f796e8caa1d2"
ARNIS_REPOSITORY = "https://github.com/louis-e/arnis"
WINDOWS_SHA256 = "e4f6f8c9e07e7b8b99a7ec7f5e7c9f8790a79ff9edc2b3003b18e2dd37855a78"
WINDOWS_URL = f"{ARNIS_REPOSITORY}/releases/download/v{ARNIS_VERSION}/arnis-windows.exe"
RELEASES = {
    "Windows": ("arnis-windows.exe", WINDOWS_SHA256),
    "Linux": ("arnis-linux.tar.gz", "abed27e7251a23124e594c72fcdb82df13e1ade467c108f664773dba390695d0"),
    "Darwin": ("arnis-mac-universal.tar.gz", "83f444fae81cbb1cc9adf4901f904253d29551504cd465f02182bde349c389c4"),
}
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=4)
def _verified(path: str, modified: int, size: int, expected=WINDOWS_SHA256) -> bool:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def runtime_binary(progress=lambda *args: None) -> Path:
    override = os.environ.get("REALITYFORGE_ARNIS_BINARY")
    if override:
        path = Path(override).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError("REALITYFORGE_ARNIS_BINARY must point to an Arnis CLI executable.")
        return path
    system = platform.system()
    if system not in RELEASES or (system == "Linux" and platform.machine().lower() not in {"amd64", "x86_64"}):
        name = "arnis.exe" if os.name == "nt" else "arnis"
        built = ROOT / "third_party" / "arnis" / "target" / "release" / name
        if built.is_file():
            return built
        raise RuntimeError("No official Arnis binary for this OS/architecture. Build third_party/arnis with cargo build --release --no-default-features, or set REALITYFORGE_ARNIS_BINARY to a compatible Arnis CLI.")
    asset, checksum = RELEASES[system]
    folder = ROOT / "data" / "engines" / f"arnis-v{ARNIS_VERSION}"
    path = folder / "arnis.exe" if system == "Windows" else folder / system.lower() / "arnis"
    archive = path if system == "Windows" else path.parent / asset
    if path.is_file():
        stat = archive.stat() if archive.is_file() else None
        if stat and _verified(str(archive), stat.st_mtime_ns, stat.st_size, checksum):
            if system != "Windows":
                # Recheck extracted bytes against the verified release archive.
                with tarfile.open(archive, "r:gz") as bundle:
                    member = _binary_member(bundle)
                    if hashlib.sha256(bundle.extractfile(member).read()).digest() != hashlib.sha256(path.read_bytes()).digest():
                        raise RuntimeError("Cached Arnis binary differs from its verified release archive.")
            return path
        raise RuntimeError("Cached Arnis executable failed its pinned SHA-256 check. Remove that cached executable and retry.")
    progress(4, "engine", "Downloading the official Arnis Rust engine (first launch)")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive.with_suffix(".download")
    digest = hashlib.sha256()
    total = 0
    url = f"{ARNIS_REPOSITORY}/releases/download/v{ARNIS_VERSION}/{asset}"
    with httpx.stream("GET", url, follow_redirects=True, timeout=180) as response:
        response.raise_for_status()
        with temporary.open("wb") as stream:
            for chunk in response.iter_bytes(1024 * 1024):
                total += len(chunk)
                if total > 128 * 1024 * 1024:
                    raise RuntimeError("Arnis download exceeds the expected release size.")
                digest.update(chunk)
                stream.write(chunk)
    if digest.hexdigest() != checksum:
        raise RuntimeError("Arnis download did not match the official pinned release checksum.")
    temporary.replace(archive)
    if system != "Windows":
        with tarfile.open(archive, "r:gz") as bundle:
            member = _binary_member(bundle)
            path.write_bytes(bundle.extractfile(member).read())
        path.chmod(0o755)
    return path


def _binary_member(bundle):
    # Extract only a regular executable; never paths/symlinks from the archive.
    matches = [m for m in bundle.getmembers() if m.isfile() and Path(m.name).name.lower() in {"arnis", "arnis-cli", "arnis-linux", "arnis-mac-universal"}]
    if len(matches) != 1 or matches[0].size > 256 * 1024 * 1024:
        raise RuntimeError("The official Arnis archive does not contain one recognized CLI executable.")
    return matches[0]


def runtime_provenance(binary: Path) -> dict:
    override = bool(os.environ.get("REALITYFORGE_ARNIS_BINARY"))
    local_build = binary.resolve().is_relative_to((ROOT / "third_party/arnis/target").resolve())
    return {"name": "Arnis", "language": "Rust", "version": ARNIS_VERSION,
            "repository": ARNIS_REPOSITORY, "source_commit": ARNIS_COMMIT,
            "distribution": "custom executable" if override or local_build else f"official unmodified {platform.system()} release",
            "sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "pinned_release_verified": not override and not local_build and platform.system() in RELEASES}
