# Research notes

These notes describe how the game was examined, translated and adapted. Addresses refer to `OnlyYou.exe` version 1.0.0.0 of the
Taiwanese edition.

## Background

*Only You* is a nightclub simulation by PSD (PRIME System Development), based on a comic series by Toshihiko Fujinami. This
project uses the Taiwanese edition published by Waei International, whose program was linked on 20 October 2000. It is written
in Visual C++ 6.0 with MFC and shares its engine with *The Bistro 2* by the same developer: the folder structure, file types and
resource layout are the same. The program was compiled with different settings, however, so patches made for *The Bistro 2* do
not carry over. Each location was found again through its strings, Windows functions and message tables.

The disc stores its files in InstallShield 6 cabinets. A reader for this format was written in Python (`tools/extract/is6cab.py`)
and in C# for the installer (`installer/Is6Cab.cs`); all 4,005 game files are extracted with matching checksums.

## Text

The text is held in four places:

| Place | Encoding | Contents |
|---|---|---|
| Script files | Big5 | Events, staff profiles, menus, places and items |
| Program resources | UTF-16 | Dialogs, menus, messages and more than 2,000 lines of conversation |
| Program data | Big5 | A small number of fixed strings |
| Sample clubs | Big5 | Text copied into the saved games |

Each text is identified by its location and a short hash of the source string. The translation files hold the identifier, the hash
and the English, and no Chinese or Japanese source text; they are not published in this repository. The build replaces 6,159 texts and stops if a text is missing, unused or
longer than its field.

The script reader converts every line to lower case before it searches for keywords. This has no effect on Chinese but would
remove the capitals from English; the patched reader leaves quoted text unchanged.

Amounts are shown with the yen sign. The program is not a Unicode program, and the sign is not available in every Windows
code page. The English text therefore carries a marker byte, which is replaced with the yen sign at the moment the text reaches
a window. The result is independent of the language settings of Windows.

## Pictures and movies

Lettering in pictures is redrawn at build time from recipes, which contain only text, positions, fonts
and colours. The original lettering is filled from the surrounding pixels, and the English lettering is drawn over it in the
picture's own palette. The shop signs of the seven districts exist in versions for day, sunset and night.

Two of the three movies use the Indeo 3 codec, which current versions of Windows no longer provide. The installer decodes them
and stores them as Microsoft Video 1, which Windows can still play. The English titles are drawn during this conversion.

## Compatibility with current versions of Windows

| Area | Change |
|---|---|
| Disc check | The checks for the disc are satisfied, because all data is installed on the hard disk. |
| Display | The 640x480 picture is enlarged in a resizable window or a borderless full screen, and mouse positions are converted accordingly. |
| Timing | The frame limiter uses a timer with a resolution of one millisecond, so that frames are evenly spaced. |
| Second start | The original program treats data belonging to other programs' windows as its own when it is started twice, which causes a crash. The patched program compares the window's class and title. |
| Status panel | The close button is removed, because a closed panel could not be opened again in the same session. |
| Sound | No change was required. The game releases the sound device while another program is in use. |

## Installer

The release contains patches in the form of instructions: ranges to be copied from the player's own files, and the project's own
bytes. A check in the release build searches every literal piece for matches with the original files; none reaches 32 bytes. The
installer verifies each original file before and each English file after patching. Two builds from the same source are
byte-identical.

## Verification

Installation from the disc image, from the unpacked disc and from an installed copy was tested, as was the refusal of damaged,
incomplete and unrelated copies. The game was tested on Windows 11 with sample clubs and with a new club, including unattended
play for more than one hour and the change of month. Windows 10 has not been tested.

## Known limitations in 1.0

- The **Opening** window shows the date one day ahead of the **Status** panel, as in the original game.
- A small number of street posters are not translated, because their text is illegible in the original pictures.
- The voice clips and songs are unchanged.
