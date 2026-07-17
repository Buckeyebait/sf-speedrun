"""Vendor Homebrew's ffmpeg + its dylib dependencies into a self-contained,
relocatable bundle (no dylibbundler available, so this does it by hand):
rewrite every LC_LOAD_DYLIB reference to a Homebrew/local path into an
@loader_path-relative one, copy the referenced dylibs alongside, ad-hoc
re-sign everything, and verify zero /opt/homebrew or /usr/local references
remain.

Run this again (from the project root) whenever Homebrew's ffmpeg is
upgraded, to refresh assets/ffmpeg/ before rebuilding the app:

    python3 scripts/vendor_ffmpeg.py assets/ffmpeg

parakeet-mlx has no fallback audio decoder — it always shells out to `ffmpeg`
(verified in .venv/lib/*/site-packages/parakeet_mlx/audio.py) — so a working,
self-contained copy has to ship inside the app for a recipient without
Homebrew. This script is what makes assets/ffmpeg/ zero-Homebrew-path.
"""
import re
import shutil
import subprocess
import sys
from pathlib import Path

SRC_FFMPEG = Path("/opt/homebrew/bin/ffmpeg").resolve()
OUT_DIR = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("vendored_ffmpeg")
BIN_DIR = OUT_DIR / "bin"
LIB_DIR = OUT_DIR / "lib"

VENDOR_PREFIXES = ("/opt/homebrew", "/usr/local")


def otool_deps(path: Path) -> list[str]:
    out = subprocess.run(["otool", "-L", str(path)], capture_output=True, text=True, check=True)
    deps = []
    for line in out.stdout.splitlines()[1:]:
        m = re.match(r"^\s+(\S+)\s+\(compatibility", line)
        if m:
            deps.append(m.group(1))
    return deps


def needs_vendoring(dep: str) -> bool:
    return dep.startswith(VENDOR_PREFIXES)


def main():
    if BIN_DIR.exists() or LIB_DIR.exists():
        shutil.rmtree(OUT_DIR, ignore_errors=True)
    BIN_DIR.mkdir(parents=True)
    LIB_DIR.mkdir(parents=True)

    dst_ffmpeg = BIN_DIR / "ffmpeg"
    shutil.copy2(SRC_FFMPEG, dst_ffmpeg)
    dst_ffmpeg.chmod(0o755)

    # BFS: collect every Homebrew/local dylib reachable from ffmpeg, copying
    # each into lib/ the first time it's seen. Dest filename MUST be the
    # referenced SONAME (Path(dep).name), not the resolved real filename —
    # Homebrew's dylibs are often versioned files behind a SONAME symlink
    # (libavdevice.62.dylib -> libavdevice.62.3.102.dylib), and every load
    # command references the SONAME. Naming the copy after the resolved
    # target instead breaks the rewritten @loader_path reference at runtime.
    to_copy = {}  # dest filename (SONAME) -> dest path in lib/
    queue = [dst_ffmpeg]
    seen_bins = set()
    while queue:
        current = queue.pop()
        if current in seen_bins:
            continue
        seen_bins.add(current)
        for dep in otool_deps(current):
            if not needs_vendoring(dep):
                continue
            soname = Path(dep).name
            dest = LIB_DIR / soname
            if soname not in to_copy:
                to_copy[soname] = dest
                if not dest.exists():
                    shutil.copy2(Path(dep).resolve(), dest)
                    dest.chmod(0o644)
                queue.append(dest)

    print(f"vendored {len(to_copy)} dylibs")

    # Rewrite every reference: ffmpeg's deps point at @loader_path/../lib/<name>;
    # each dylib's deps (and its own id) point at @loader_path/<name> (siblings).
    def rewrite(path: Path, is_top_level: bool):
        for dep in otool_deps(path):
            if not needs_vendoring(dep):
                continue
            name = Path(dep).name
            new = f"@loader_path/../lib/{name}" if is_top_level else f"@loader_path/{name}"
            subprocess.run(
                ["install_name_tool", "-change", dep, new, str(path)], check=True
            )
        if not is_top_level:
            subprocess.run(
                ["install_name_tool", "-id", f"@loader_path/{path.name}", str(path)], check=True
            )
        subprocess.run(["codesign", "--force", "--sign", "-", str(path)], check=True)

    rewrite(dst_ffmpeg, is_top_level=True)
    for dest in to_copy.values():
        rewrite(dest, is_top_level=False)

    # Verify: nothing left points at Homebrew/local.
    bad = []
    for p in [dst_ffmpeg, *LIB_DIR.iterdir()]:
        for dep in otool_deps(p):
            if needs_vendoring(dep):
                bad.append((p.name, dep))
    if bad:
        print("STILL REFERENCES HOMEBREW PATHS:")
        for name, dep in bad:
            print(f"  {name} -> {dep}")
        sys.exit(1)

    print(f"clean: {dst_ffmpeg} + {len(list(LIB_DIR.iterdir()))} libs, zero Homebrew/local refs")
    size = sum(f.stat().st_size for f in OUT_DIR.rglob("*") if f.is_file())
    print(f"total size: {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
