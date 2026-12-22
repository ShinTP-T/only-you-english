# Installing the English Edition

[Guide home](README.md) · **Installing** · [Settings and saved games](settings.md) · [Troubleshooting](troubleshooting.md) ·
[Player's Manual](../../manual/oy_manual.md)

---

## Contents

[Requirements](#requirements) · [Identifying the edition](#identifying-the-edition) · [Copies of the game](#copies-of-the-game) ·
[Installer steps](#installer-steps) · [First start](#first-start) · [Updating](#updating) · [Moving the game](#moving-the-game) ·
[Uninstalling](#uninstalling)

## Requirements

| | |
|---|---|
| **Windows** | Windows 11: tested. Windows 10 is expected to work but has not been tested. Windows in S mode and PCs with Smart App Control switched on do not run unsigned programs. |
| **Game** | *Only You* for Windows, Taiwanese edition (Waei International, 2000) |
| **Disk space** | About 110 MB after installation; about 220 MB during installation |
| **Rights** | No administrator rights are required. The game is installed for the current Windows user. |

## Identifying the edition

The English Edition is made for the Taiwanese release, *Only You 媚力夜總會*, version 1.0.0.0 of the program
`OnlyYou.exe`. The installer identifies the edition by the contents of its files and not by their names or folders. All
4,005 game files must be present and unchanged. The Japanese edition and copies with modified files cannot be used.

## Copies of the game

### Disc
Insert the disc and start the installer, which searches the disc drives. If the disc is not found, choose **Folder...** and
select the drive.

### Disc image
Choose **File...** and select the `.iso`, `.img`, `.bin` or `.mdf` file. The image is read directly and does not need to be
mounted. If an image consists of several files, such as `.cue` with `.bin` or `.mds` with `.mdf`, the larger file (`.bin` or
`.mdf`) is the correct choice.

### Folder
Choose **Folder...** and select an installed copy of the original game or a folder containing all files of the disc.
Subfolders are searched as well.

### Archive (.zip, .rar or .7z)
An archive must be extracted first, for example with 7-Zip. The extracted folder or the disc image in it is then selected as
described above.

## Installer steps

1. **Download** `OnlyYou-English-Setup-1.0.0.exe` from [the latest release](../../../../releases/latest) and start it. The
   installer is not digitally signed. If Windows shows the message "Windows protected your PC", choose **More info** > **Run
   anyway**.
2. **Copy of the game.** The installer searches for a copy and verifies every file by its SHA-256 checksum. **Next** becomes
   available when all files have been verified.

   ![The first page of the installer, with a verified copy of the game](../media/setup_copy.png)

3. **Installation folder.** The proposed folder can normally be kept. The folder must be on a local drive and must be empty or
   contain an earlier installation of the English Edition.

   ![The second page of the installer, with the installation folder](../media/setup_folder.png)

4. **Install.** The installer copies and patches the files, converts the three movies, checks the result and creates the
   shortcuts. If a first installation is cancelled, the files written so
   far are removed. A cancelled update leaves the game incomplete until the installer is run again.
5. **Finish.** The last page offers to start the game and to open the manual.

## First start

The game is started from the Start menu with **Only You (English)**; **Only You Manual** is listed beside it. The game opens in
full screen, with music and sound effects switched on. The opening movie can be followed by a sample club (**Samples** menu) or a
new club; see the [quick start](../../manual/oy_manual.md#1-quick-start).

## Updating

A newer installer is run in the same way, and the folder of the existing installation is selected. The game files are replaced;
the saved games and the settings are kept. Running the same version again repairs a damaged installation.

## Moving the game

The game finds its files through settings stored in Windows and must remain in the folder in which it was installed. If the
folder has been moved, the installer must be run again.

## Uninstalling

In **Windows Settings > Apps > Installed apps** (Windows 10: **Apps & features**), select **Only You: Hostess Club King -
English Edition** and choose **Uninstall**. The installed files, the shortcuts and the game's settings are removed. Saved games
and other files created by the player are kept, as is the original copy of the game.
