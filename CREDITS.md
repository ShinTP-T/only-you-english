# Credits

## Original game

*Only You* © 2000 PSD (PRIME System Development). Taiwanese edition by Waei International Digital Entertainment.
Characters and original story © Toshihiko Fujinami / Fusosha. All game content belongs to its owners.

This is an unofficial fan project. It is not affiliated with or endorsed by PSD, Waei, Toshihiko Fujinami or Fusosha. All
trademarks belong to their owners.

The release contains no complete game files. It holds only the changes this project makes (text, code and re-lettered
pictures) and rebuilds everything else from a copy of the game that the player owns.

## Project

- **Project lead, translation decisions, play-testing and approval of all changes:** JWS.
- **Translation, tools and reverse engineering:** carried out with an AI assistant (Anthropic's Claude, in Claude Code)
  under the direction and review of JWS.

## Included software

- **Indeo 3 decoder:** `installer/Indeo3.cs` is a C# port of the decoder in FFmpeg (© 2009-2011 Maxim Poliakovski), used
  by the installer to convert the movies. Licence: LGPL-2.1-or-later. The source and the conditions are given in
  [docs/third_party.md](docs/third_party.md).

## Tools

- **Python**, with `pefile`, `numpy`, `Pillow` and `capstone`: the project's own build and analysis tools.
- **.NET Framework C# compiler**, included in Windows: the installer.

None of these tools is part of the release.
