"""Compile the self-contained Setup EXE with Windows' own C# compiler (.NET Framework 4.x csc.exe; no SDK needed).
The patch JSON is embedded uncompressed as the resource "patch.json", next to the small "Uninstall.exe".

usage: python -I installer/build_setup.py <patch.json> <out.exe>
"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("game", HERE.parent / "tools" / "oy" / "game.py")
game = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(game)
# The movies' English lettering (made by tools/oy/movies.py), embedded as "movies.dat". Without it Setup
# converts the movies but keeps their lettering (test builds only; the release check must require it).
MOVIES = HERE.parent / "translation" / "oy" / "movies.dat"
# Compiled together. MovieConvert.cs, Indeo3.cs (LGPL-2.1), Video1Enc.cs and AviIO.cs are the movie converter
# (see docs/third_party.md); MovieHook.cs adapts it to Setup.
SOURCES = ["setup.cs", "SetupUI.cs", "DiscImage.cs", "Is6Cab.cs", "MovieHook.cs", "Video1Dec.cs", "MovieConvert.cs", "MovieEdits.cs",
           "Indeo3.cs", "Video1Enc.cs", "AviIO.cs"]
_WIN = Path(r"C:\Windows\Microsoft.NET")
FW = next((d for d in (_WIN / "Framework64" / "v4.0.30319", _WIN / "Framework" / "v4.0.30319") if (d / "csc.exe").exists()),
          _WIN / "Framework64" / "v4.0.30319")
REFS = ["System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll", "System.Web.Extensions.dll",
        "System.IO.Compression.dll"]


def build(patch_json: Path, out: Path, movies: Path = MOVIES) -> Path:
    """Setup carries the patch as plain JSON (not compressed: the file can be inspected, and the result doesn't depend on
    the Python version's zlib) and a small Uninstall.exe: the same sources compiled without the patch and the movies."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        app = Path(td) / "App.cs"
        app.write_text(game.setup_constants(), encoding="utf-8", newline="\n")
        man = Path(td) / "setup.manifest"
        man.write_text((HERE / "setup.manifest").read_text(encoding="utf-8").replace("{SLUG}", game.SLUG)
                       .replace("{TITLE}", game.PRODUCT + " Setup").replace("{VERSION}", game.VERSION + ".0"),
                       encoding="utf-8", newline="\n")

        def compile_exe(name: str, resources: list, inner: bytes = b"") -> bytes:
            exe = Path(td) / name                          # csc stores this name in the file: never the caller's
            cmd = [str(FW / "csc.exe"), "/nologo", "/optimize+", "/warnaserror+", "/platform:anycpu", "/target:winexe",
                   "/debug-", "/out:" + str(exe), "/win32manifest:" + str(man)]
            cmd += [f"/resource:{p},{n}" for p, n in resources]
            cmd += ["/r:" + str(FW / r) for r in REFS]
            cmd += [str(app)] + [str(HERE / s) for s in SOURCES]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode:
                raise SystemExit("csc failed:\n" + r.stdout + r.stderr)
            return reproducible(exe.read_bytes(), inner)

        un = Path(td) / "un.bin"
        un.write_bytes(compile_exe("Uninstall.exe", []))
        res = [(patch_json, "patch.json"), (un, "Uninstall.exe")]
        if movies.exists():
            res.append((movies, "movies.dat"))
        else:
            print("note: no movies.dat, so the movies keep their original lettering")
        out.write_bytes(compile_exe(game.SLUG + "Setup.exe", res, un.read_bytes()))
    return out


def reproducible(b: bytes, inner: bytes = b"") -> bytes:
    """The .NET Framework csc has no /deterministic: it stamps the build time into the PE header and a random module
    id (MVID) into the metadata, the same id also as text in "<PrivateImplementationDetails>{...}". Replace them with
    values derived from the rest of the file, so the same sources always give the same Setup (release check).
    inner: an already treated program embedded in this one, whose own id must stay."""
    import hashlib
    import re
    import struct
    import uuid
    b = bytearray(b)
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    struct.pack_into("<I", b, pe + 8, 0)                      # TimeDateStamp
    ids = [m for m in re.finditer(rb"<PrivateImplementationDetails>\{([0-9A-F-]{36})\}", b) if m.group(1) not in inner]
    if len(ids) != 1:
        raise SystemExit(f"reproducible: {len(ids)} <PrivateImplementationDetails> ids found (expected 1)")
    m = ids[0]
    mvid = uuid.UUID(m.group(1).decode()).bytes_le
    at = [i for i in range(len(b)) if b.startswith(mvid, i)] if b.count(mvid) else []
    if len(at) != 1:
        raise SystemExit(f"reproducible: the module id occurs {len(at)} times (expected 1)")
    b[at[0]:at[0] + 16] = bytes(16)
    b[m.start(1):m.end(1)] = b"0" * 36
    new = uuid.UUID(bytes=hashlib.sha256(bytes(b)).digest()[:16], version=4)
    b[at[0]:at[0] + 16] = new.bytes_le
    b[m.start(1):m.end(1)] = str(new).upper().encode("ascii")
    return bytes(b)



if __name__ == "__main__":
    print(build(Path(sys.argv[1]), Path(sys.argv[2])))
