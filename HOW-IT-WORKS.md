# How it works

## The idea

A **layout** is a snapshot of your video tracks at one moment: for each track (V1, V2, V3… up to the number you choose), it remembers the clip's Transform, Cropping and Composite settings, and whether the clip is on or off. If a track is empty at that moment, the layout remembers that too.

Applying a layout copies those settings onto the clips **under the playhead**. Nothing is cut or moved; only the settings change. This works well when your multicam footage is already cut into segments on stacked tracks, for example:

- V1: overhead camera
- V2: screen capture
- V3: front camera

Each layout is then a different arrangement of the same cameras.

## Everyday use

1. Put the playhead over a segment.
2. Click a layout button. All tracks are updated at once.

Changes show in the viewer once playback is stopped.

### Saving a layout

Set up a segment by hand the way you like it, put the playhead over it, click **Save current…** and give it a name. It appears as a new button. You can have up to 48 layouts.

### Copy from previous

Click **Copy from previous** to make the segment under the playhead look like the one just before the cut. Handy after you add a new cut: no need to find the right layout again.

### Undo last apply

Puts back the settings from before your last click (a layout or Copy from previous). It only remembers the last one.

## The window

![Edit mode](images/edit-mode.png)

From the top:

- **Columns**: how many columns of layout buttons.
- **Tracks to use**: how many video tracks a layout covers (V1 up to this number). Default 3.
- **Save current…**: save the tracks under the playhead as a new layout.
- **Edit Presets**: click a layout to select it, then **Move**, **Rename…**, **Overwrite…** (with what's under the playhead now) or **Delete…**. Click **Exit Edit Presets** when done.
- **Your layout buttons.**
- **Copy from previous** and **Undo last apply.**
- **Compact mode ▸** and **Settings…**

### Compact mode

<img src="images/compact-mode.png" width="160" alt="Compact mode">

A small window with only your layout buttons, **Copy Previous**, a column picker, undo (**↩**) and **✎** to go back to the full window. Drag it next to your timeline. The panel remembers which mode you used and where the windows were.

The panel never takes keyboard focus, so your timeline shortcuts (like holding K and tapping J or L to step frames) keep working after you click a button.

### Settings

![Settings](images/settings.png)

- **Export… / Import (add)… / Import (replace all)**: save your layouts to a file, or load them (for a backup or another computer). Before an import, your current layouts are saved to `layouts before import.json` in the data folder.
- **Menu items for keyboard shortcuts** (off by default): adds each layout, plus Undo and Copy previous, to **Workspace > Scripts > RLM Shortcuts**. On a Mac you can then give them keyboard shortcuts in System Settings > Keyboard > Keyboard Shortcuts > App Shortcuts (choose DaVinci Resolve and type the exact menu name).

## Good to know

- **Different resolutions:** positions and crops are saved relative to the frame size, so a layout saved at 1080p works on a 4K timeline.
- **Locked tracks** are skipped, and the panel tells you.
- **No keyframes:** layouts set fixed values; they don't animate.
- **Where your layouts are kept:**
  - Mac: `~/Library/Application Support/Resolve Layout Manager/`
  - Windows: `%APPDATA%\Resolve Layout Manager\`

  `layouts.json` is your layouts (with a `.bak` backup made on every save). `rlm.log` records what the panel did, which helps if something goes wrong.
- **Closing:** you can quit Resolve with the panel open.
