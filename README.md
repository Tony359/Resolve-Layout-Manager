# Resolve Layout Manager

**One-click picture-in-picture layouts for DaVinci Resolve.**

If you edit multicam videos with several cameras on screen at once (a big background shot with smaller windows on top), you probably set up the same layouts over and over: position, zoom, crop, which camera is visible. Resolve Layout Manager saves those layouts as buttons. Put the playhead over a part of your timeline, click a button, and every track is set up in one go.

![Edit mode](images/edit-mode.png)

## What it does

- **Save a layout** from what's on the timeline right now: position, zoom, crop, rotation, opacity, composite mode and whether each clip is on or off, for each video track.
- **Apply a layout** to the clips under the playhead with one click. No cuts, no copying attributes.
- **Copy from previous**: make the current segment look like the one just before the cut.
- **Undo last apply**, if you clicked the wrong one.
- **Compact mode**: a small window with just your layout buttons, to keep next to the timeline.
- **Export / import** your layouts as a file, for backups or another computer.
- Layouts work at any resolution: a layout saved on a 1080p timeline works on a 4K one.

| Compact mode | Settings |
|---|---|
| ![Compact mode](images/compact-mode.png) | ![Settings](images/settings.png) |

## Requirements

- **DaVinci Resolve Studio** (the paid version), downloaded from Blackmagic Design's website. The free version and the Mac App Store version don't support script windows like this one.
- **Python 3** from python.org (3.13 recommended; 3.14 also works on macOS).
- Tested on **Resolve Studio 20** (macOS). It should also work on Resolve 21 and on Windows, but neither has been tested yet.

## Install

1. Install Python ([instructions](INSTALL.md#1-install-python)).
2. Download the latest zip from **[Releases](../../releases)** and unzip it.
3. Copy `Resolve Layout Manager.py` into Resolve's scripts folder ([where that is](INSTALL.md#2-install-the-script)).
4. Restart Resolve. On the Edit page, open **Workspace > Scripts > Resolve Layout Manager**.

Full step-by-step instructions, including troubleshooting: **[INSTALL.md](INSTALL.md)**

How to use it: **[HOW-IT-WORKS.md](HOW-IT-WORKS.md)**

## Licence

MIT License with the Commons Clause: free to use, change and share, including for paid video work, but you may not sell the software itself. See [LICENSE](LICENSE).

Made by [Tony359](https://github.com/Tony359).
