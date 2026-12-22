"""Build the release into dist/ (git-ignored): one command, run with a Python that has pefile and numpy.

  python -I tools/oy/release.py --source <your disc image or folder>

--source is anything tools/oy/prepare.py accepts. The version is VERSION in tools/oy/game.py. Steps, each of which stops the release on failure:
  repository check (no Chinese or Japanese text, no developer-machine details in published files)
  -> prepare.py (build/release/base: the clean, hash-checked game) -> build.py (build/release/en)
  -> THIRD-PARTY.txt (docs/third_party.md) + Manual.html (manual/oy_manual.md)
  -> patch (tools/oy/patchkit.py) -> leak check -> apply + verify
  -> dist/OnlyYou-English-Setup-<version>.exe (installer/build_setup.py; the patch is embedded)
  -> dist/THIRD-PARTY.txt, dist/LICENSE.md, dist/SHA256SUMS -> output check (no developer-machine details in dist/).
"""
import argparse
import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "oy"))
sys.path.insert(0, str(ROOT / "installer"))
import build_setup  # noqa: E402
import game  # noqa: E402
import mdhtml  # noqa: E402
import patchkit  # noqa: E402

CJK = re.compile("[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]")
CHECKED = ("translation/", "tools/", "installer/", "manifests/", "tests/", "docs/", "manual/", "README", "LICENSE", "CHANGELOG", "CREDITS",
           ".github/")
NO_CJK = CHECKED
TITLE_ZH = "Only You \u5a9a\u529b\u591c\u7e3d\u6703"  # the game's own title: these pages may name it
TITLE_IN = ("README.md", "docs/guide/installing.md")
GENERIC = [r"\b[a-z]:[\\/]+(users|documents and settings)[\\/]", r"/[a-z]/users/", r"\\\\[\w.-]+\\[\w$.-]+",
           r"AppData[\\/]+Local[\\/]+Temp", r"\b[\w.+-]{2,}@[\w-]{2,}(\.[\w-]+)*\.[a-z]{2,}\b"]
EMAIL_OK = re.compile(r"(?i)noreply@")


def private_patterns():
    """GENERIC + this machine's identity (user, computer, profile, repository path) + work/private_patterns.txt."""
    pats = list(GENERIC)
    for var in ("COMPUTERNAME", "USERPROFILE", "USERDOMAIN"):
        v = os.environ.get(var, "")
        if len(v) >= 3:
            pats += [re.escape(v), re.escape(v.replace("\\", "/"))]
    user = os.environ.get("USERNAME", "")
    if len(user) >= 3:
        pats.append(r"\b" + re.escape(user) + r"\b")
    pats += [re.escape(str(ROOT)), re.escape(str(ROOT).replace("\\", "/"))]
    extra = ROOT / "work" / "private_patterns.txt"
    if extra.exists():
        pats += [ln.strip() for ln in extra.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    return re.compile("(?i)" + "|".join(f"(?:{p})" for p in pats))


def private_hits(text, rx):
    return any(not EMAIL_OK.search(m.group(0)) for m in rx.finditer(text))


def sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def repo_check(rx):
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, check=True).stdout
    bad = []
    for name in sorted(set(filter(None, out.decode("utf-8").split("\0")))):
        if not name.startswith(CHECKED) or not (ROOT / name).is_file():
            continue
        if name.endswith((".png", ".dat")):              # pictures and packed data: look at the readable parts only
            data = (ROOT / name).read_bytes()
            data = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
            if private_hits(b"\n".join(re.findall(rb"[\x20-\x7e]{6,}", data)).decode("ascii"), rx):
                bad.append(name)
            continue
        text = (ROOT / name).read_bytes().decode("utf-8", "replace")
        for n, line in enumerate(text.splitlines(), 1):
            cjk = CJK.search(line.replace(TITLE_ZH, "") if name in TITLE_IN else line)
            if (name.startswith(NO_CJK) and cjk) or private_hits(line, rx):
                bad.append(f"{name}:{n}")
    if bad:
        raise SystemExit("REPO CHECK FAILED (CJK text or a private detail in files to be published):\n  " + "\n  ".join(bad[:40]))


def output_check(rx, *paths):
    bad = []
    for path in paths:
        for p in (sorted(path.rglob("*")) if path.is_dir() else [path]):
            if not p.is_file():
                continue
            b = p.read_bytes()
            runs8 = b"\n".join(re.findall(rb"[\x20-\x7e]{4,}", b)).decode("ascii")
            runs16 = "\n".join(m.decode("utf-16-le") for m in re.findall(rb"(?:[\x20-\x7e]\x00){4,}", b))
            if private_hits(runs8, rx) or private_hits(runs16, rx):
                bad.append(str(p))
    if bad:
        raise SystemExit("OUTPUT CHECK FAILED (a private detail in the release files):\n  " + "\n  ".join(bad))


def third_party_text() -> bytes:
    md = (ROOT / "docs" / "third_party.md").read_text(encoding="utf-8")
    txt = game.PRODUCT + ": third-party code\r\n\r\n" + md.replace("\r\n", "\n").replace("\n", "\r\n")
    if not txt.isascii():
        raise SystemExit("docs/third_party.md must be ASCII")
    return txt.encode("ascii")


MANUAL_MD = ROOT / "manual" / "oy_manual.md"


def manual_html() -> bytes:
    """Manual.html for the install folder (= installer App.Manual): the player's manual as one offline page.
    The page is ASCII (the yen sign becomes &#165;), so it reads the same whatever the player's code page."""
    md = MANUAL_MD.read_text(encoding="utf-8")
    if CJK.search(md):
        raise SystemExit("manual/oy_manual.md must not contain Chinese or Japanese text")
    bad = sorted({c for c in md if ord(c) > 126 and c != chr(0xA5)})
    if bad:
        raise SystemExit(f"manual/oy_manual.md: only ASCII and the yen sign are allowed, found {bad!r}")
    return mdhtml.convert(md, base=MANUAL_MD.parent).replace("\n", "\r\n").encode("ascii")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, action="append", required=True, help="your disc image or folder")
    a = ap.parse_args()
    try:
        import numpy  # noqa: F401
        import pefile  # noqa: F401
    except ImportError:
        raise SystemExit("needs a Python with numpy and pefile installed: python -I tools/oy/release.py ...")
    if not build_setup.MOVIES.exists():
        raise SystemExit("translation/oy/movies.dat is missing: the movies would keep their original lettering")
    rel, dist = ROOT / "build" / "release", ROOT / "dist"
    base, en = rel / "base", rel / "en"

    print("== repository check")
    rx = private_patterns()
    repo_check(rx)

    if rel.exists():
        shutil.rmtree(rel)
    rel.mkdir(parents=True)
    dist.mkdir(exist_ok=True)
    for f in dist.iterdir():
        shutil.rmtree(f) if f.is_dir() else f.unlink()

    print("== prepare")
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/oy/prepare.py"), str(base), *[str(p.resolve()) for p in a.source]], check=True)

    print("== build")
    b = subprocess.run([sys.executable, "-I", str(ROOT / "tools/oy/build.py"), str(base), str(en)],
                       capture_output=True, text=True, encoding="utf-8")
    print(b.stdout[-2000:], b.stderr[-2000:], sep="")
    if b.returncode != 0:
        raise SystemExit("BUILD FAILED")
    (en / "THIRD-PARTY.txt").write_bytes(third_party_text())
    (en / "Manual.html").write_bytes(manual_html())                # = installer App.Manual

    print("== patch")
    import json
    patch = patchkit.make(base, en, f"{game.PRODUCT} {game.VERSION}")
    pj = rel / "patch.json"
    pj.write_text(json.dumps(patch, separators=(",", ":")), encoding="utf-8")
    lit = sum(len(hx) // 2 for f in patch["files"] for _, hx in f["runs"])
    print(f"{len(patch['files'])} files patched, {lit:,} literal bytes; patch.json {pj.stat().st_size:,} bytes")

    print("== leak check")
    n, where = patchkit.check(base, patch)
    print(f"longest literal piece also in an original file: {n if n >= 8 else '< 8'} bytes ({where}); "
          f"limit {patchkit.LEAK_LIMIT}")
    if n >= patchkit.LEAK_LIMIT:
        raise SystemExit("LEAK CHECK FAILED: the patch would carry original game bytes")

    print("== apply + verify")
    print("\n".join(patchkit.apply(base, patch, rel / "applied")))
    for p in en.rglob("*"):
        if p.is_file() and (rel / "applied" / p.relative_to(en)).read_bytes() != p.read_bytes():
            raise SystemExit(f"APPLY CHECK FAILED: {p.relative_to(en)}")
    shutil.rmtree(rel / "applied")

    print("== setup")
    exe = dist / f"OnlyYou-English-Setup-{game.VERSION}.exe"
    build_setup.build(pj, exe)
    (dist / "THIRD-PARTY.txt").write_bytes(third_party_text())
    shutil.copyfile(ROOT / "LICENSE.md", dist / "LICENSE.md")
    print(f"{exe.name}: {exe.stat().st_size:,} bytes")

    sums = "".join(f"{sha_file(p)} *{p.name}\n" for p in sorted(dist.iterdir()) if p.is_file() and p.name != "SHA256SUMS")
    (dist / "SHA256SUMS").write_text(sums, encoding="ascii", newline="\n")
    print(sums, end="")

    print("== output check")
    output_check(rx, dist, en / game.EXE)
    print("no private details in dist/ or the English program")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
