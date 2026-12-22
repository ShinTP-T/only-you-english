# Third-party code

| File | Origin | License |
|---|---|---|
| `installer/Indeo3.cs` | C# port of FFmpeg `libavcodec/indeo3.c` + `indeo3data.h` (Intel Indeo 3 decoder, (c) 2009-2011 Maxim Poliakovski) | LGPL-2.1-or-later |

`installer/Indeo3.cs` is kept as a separate source file with its LGPL notice in the header.
Anyone may replace or modify it and rebuild the installer with the stock .NET Framework 4 `csc.exe`
(`python -I installer/build_setup.py <patch.json> <out.exe>`, or `tools/oy/release.py`). All other
files under `installer/` are original project code.

FFmpeg itself was used only as a reference during development; it is not part of the release.

- Source of the decoder in this release: `installer/Indeo3.cs` in this project's repository.
- Original FFmpeg source: https://git.ffmpeg.org/ffmpeg.git (`libavcodec/indeo3.c`).
- License text (LGPL 2.1): https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html
