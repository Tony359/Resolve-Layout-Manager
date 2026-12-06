# Installing Resolve Layout Manager

You need:

- **DaVinci Resolve Studio**, downloaded from [Blackmagic Design's website](https://www.blackmagicdesign.com/support/). The free version and the **Mac App Store** version can't run it.
- **Python 3** (step 1).
- The script (step 2).

Tested on **Resolve Studio 20** on macOS. It should also work on Resolve 21 and on Windows, but neither has been tested yet. Feedback welcome.

---

## 1. Install Python

Resolve runs the script with the Python installed on your computer. **Python 3.13** is recommended. Python 3.14 also works (tested on macOS).

### Mac

1. Go to [python.org/downloads/macos](https://www.python.org/downloads/macos/).
2. Under the latest **Python 3.13** release, click **Download macOS installer** (a `.pkg` file).
3. Open it and click through the installer.

> **Don't use Homebrew Python.** Resolve often can't find Python installed with `brew install python`, so the script won't appear in the menu. Install the python.org version, even if you already have Homebrew Python (they can live side by side).

### Windows

1. Go to [python.org/downloads/windows](https://www.python.org/downloads/windows/).
2. Under the latest **Python 3.13** release, click **Download Windows installer (64-bit)**.
3. Run it. On the first screen:
   - tick **Add python.exe to PATH**
   - click **Customize installation**, then **Next**, and tick **Install Python 3.13 for all users**
   - click **Install**.

> Use the classic 64-bit installer above, not the Microsoft Store version or the new "Python install manager". Resolve needs 64-bit Python installed for all users.

---

## 2. Install the script

1. Download the latest zip from the **[Releases](../../releases)** page and unzip it.
2. Copy **`Resolve Layout Manager.py`** into the folder below. **Keep the exact file name.** The keyboard-shortcut menu items rely on it.

### Mac

```
~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Edit/
```

The `Library` folder is hidden. In Finder, press **Cmd + Shift + G**, paste the path above and press Enter. If the `Edit` folder doesn't exist, create it.

### Windows

```
%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Edit\
```

Paste this into the File Explorer address bar and press Enter. If the `Edit` folder doesn't exist, create it.

---

## 3. Open it

1. Restart DaVinci Resolve.
2. Go to the **Edit** page.
3. Open **Workspace > Scripts > Resolve Layout Manager**.

See [HOW-IT-WORKS.md](HOW-IT-WORKS.md) for how to use it.

---

## Troubleshooting

**The script isn't in Workspace > Scripts**

- Restart Resolve after copying the file.
- Check the file is in the `Edit` folder above, and named exactly `Resolve Layout Manager.py`.
- Check that Resolve can find Python: open **Workspace > Console** and click **Py3** at the top. If it says Python isn't installed, install it from python.org (step 1). Homebrew Python is the usual cause on a Mac.
- Make sure you're running **Resolve Studio**, downloaded from Blackmagic Design (not the free version or the Mac App Store version).

**Which Python is Resolve using?**

In **Workspace > Console**, click **Py3** and type:

```
import sys; print(sys.version)
```

**Something else went wrong**

The panel keeps a log in its data folder. Messages also appear in Workspace > Console.

- Mac: `~/Library/Application Support/Resolve Layout Manager/rlm.log`
- Windows: `%APPDATA%\Resolve Layout Manager\rlm.log`

---

## Updating

Replace `Resolve Layout Manager.py` with the new one and restart Resolve. Your layouts and settings are kept.

## Uninstalling

1. Delete `Resolve Layout Manager.py`, and the `RLM Shortcuts` folder next to it if there is one.
2. To remove your layouts too, delete the data folder:
   - Mac: `~/Library/Application Support/Resolve Layout Manager/`
   - Windows: `%APPDATA%\Resolve Layout Manager\`
