# Resolve Layout Manager (RLM) for DaVinci Resolve
# Save and recall multi-track picture-in-picture layouts with one click.
# (Called "PiP Layouts" up to version 1.16.)
#
# Version 1.35
#
# https://github.com/Tony359/Resolve-Layout-Manager
# Licence: MIT with the Commons Clause (free to use, not to sell). See LICENSE.
# Copyright (c) 2026 Tony359
#
# INSTALL (full instructions in INSTALL.md)
#   Copy this file, keeping the name "Resolve Layout Manager.py", into:
#     macOS:   ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Edit/
#     Windows: %APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Edit\
#   In Resolve (Edit page): Workspace > Scripts > Resolve Layout Manager
#
# REQUIREMENTS
#   - DaVinci Resolve Studio (script UI panels need Studio)
#   - Python 3.6 or newer installed (python.org installer recommended)
#
# HOW IT WORKS
#   A layout stores the Transform / Cropping / Composite settings of the clip
#   under the playhead on each video track (V1 to V3 by default), plus whether
#   the clip is enabled; empty spots are stored too. Applying a layout writes
#   those settings to the clips under the playhead. Position and crop values are
#   stored relative to the frame size, so 1080p layouts work on 4K timelines.
#
#   Optional (Settings… > tick box, off by default): every layout also gets a
#   menu item, "RLM - <name>", in Workspace > Scripts > RLM Shortcuts, so you
#   can give it a keyboard shortcut in macOS
#   (System Settings > Keyboard > Keyboard Shortcuts > App Shortcuts).
#
#   Layouts are kept in
#   ~/Library/Application Support/Resolve Layout Manager/layouts.json

import json
import os
import re
import shutil
import sys
import time
import traceback

VERSION = "1.35"
APP_NAME = "Resolve Layout Manager"
SHORT_NAME = "RLM"  # compact window title
MAIN_NAME = "Resolve Layout Manager.py"
STUB_MARKER = "# PIP-LAYOUTS-STUB"
STUB_PREFIX = "RLM - "
UNDO_STUB_TITLE = "RLM - Undo last apply"
COPY_STUB_TITLE = "RLM - Copy previous segment"
MAX_LAYOUTS = 48
MAX_TRACKS = 8
FRONT_KEY = "RLM.FrontWindow"  # ID of the panel window on screen, so a second copy can raise it
MAX_NAME_LEN = 40
DEFAULT_TRACKS = 3  # layouts manage V1..V3 unless changed in the panel


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

def _paths():
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        data = os.path.join(home, "Library", "Application Support", "Resolve Layout Manager")
        scripts = os.path.join(home, "Library", "Application Support", "Blackmagic Design",
                               "DaVinci Resolve", "Fusion", "Scripts", "Edit")
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", home)
        data = os.path.join(appdata, "Resolve Layout Manager")
        scripts = os.path.join(appdata, "Blackmagic Design", "DaVinci Resolve", "Support",
                               "Fusion", "Scripts", "Edit")
    else:
        data = os.path.join(home, ".resolve_layout_manager")
        scripts = os.path.join(home, ".local", "share", "DaVinciResolve", "Fusion", "Scripts", "Edit")
    # Overrides (used for testing)
    data = os.environ.get("PIP_LAYOUTS_DATA_DIR", data)
    scripts = os.environ.get("PIP_LAYOUTS_SCRIPTS_DIR", scripts)
    return data, scripts


DATA_DIR, SCRIPTS_DIR = _paths()


def _migrate_old_data():
    """Versions before 1.17 kept their data in a 'PiP Layouts' folder: copy it over once."""
    old = os.path.join(os.path.dirname(DATA_DIR), "PiP Layouts")
    if os.environ.get("PIP_LAYOUTS_DATA_DIR") or os.path.isdir(DATA_DIR) or not os.path.isdir(old):
        return
    try:
        shutil.copytree(old, DATA_DIR)
        print("[RLM] Layouts copied from %s" % old)
    except Exception as e:
        print("[RLM] Could not copy old layouts from %s: %s" % (old, e))


_migrate_old_data()
LAYOUTS_FILE = os.path.join(DATA_DIR, "layouts.json")
UNDO_FILE = os.path.join(DATA_DIR, "last_apply.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")


def main_script_path():
    """Where this script lives, so the menu-item stubs can call it."""
    p = globals().get("PIP_MAIN")
    if p:
        return p
    try:
        f = os.path.abspath(__file__)  # noqa: F821 (may not exist inside Resolve)
        if os.path.basename(f) == MAIN_NAME:
            return f
    except Exception:
        pass
    return os.path.join(SCRIPTS_DIR, MAIN_NAME)


class PipError(Exception):
    """An error with a message meant for the user."""


LOG_FILE = os.path.join(DATA_DIR, "rlm.log")


def log(msg):
    line = "[RLM] " + str(msg)
    print(line)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 300000:
            os.replace(LOG_FILE, LOG_FILE + ".old")  # keep the log small
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except Exception:
        pass


# --------------------------------------------------------------------------
# Which Inspector settings are stored
#   "x" = horizontal pixels, stored as a fraction of frame width
#   "y" = vertical pixels, stored as a fraction of frame height
#   "raw" = stored as-is
# The order matters: it is the order the values are written back.
# --------------------------------------------------------------------------

PROPS = [
    ("CropRetain", "raw"),      # Cropping > Retain Image Position (written first)
    ("ZoomGang", "raw"),        # handled specially (see apply_item)
    ("ZoomX", "raw"),
    ("ZoomY", "raw"),
    ("CropLeft", "x"),
    ("CropRight", "x"),
    ("CropTop", "y"),
    ("CropBottom", "y"),
    ("CropSoftness", "raw"),
    ("Pan", "x"),               # Position X
    ("Tilt", "y"),              # Position Y
    ("RotationAngle", "raw"),
    ("AnchorPointX", "x"),
    ("AnchorPointY", "y"),
    ("Pitch", "raw"),
    ("Yaw", "raw"),
    ("FlipX", "raw"),
    ("FlipY", "raw"),
    ("Opacity", "raw"),
    ("CompositeMode", "raw"),
]


# --------------------------------------------------------------------------
# Storage
# --------------------------------------------------------------------------

def _empty_store():
    return {"version": 1, "layouts": []}


def load_store():
    try:
        with open(LAYOUTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("layouts"), list):
            return data
        log("layouts.json has an unexpected format, starting empty")
    except FileNotFoundError:
        pass
    except Exception as e:
        log("Could not read layouts.json (%s). A backup may be in layouts.json.bak" % e)
        raise PipError("Could not read layouts.json: %s" % e)
    return _empty_store()


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def save_store(store):
    if os.path.exists(LAYOUTS_FILE):
        try:
            shutil.copyfile(LAYOUTS_FILE, LAYOUTS_FILE + ".bak")
        except Exception:
            pass
    _write_json(LAYOUTS_FILE, store)


def find_layout(store, name):
    for i, lay in enumerate(store["layouts"]):
        if lay.get("name") == name:
            return i, lay
    return -1, None


def clean_name(name):
    name = (name or "").strip()
    if not name:
        raise PipError("Type a name for the layout first.")
    if len(name) > MAX_NAME_LEN:
        raise PipError("Name too long (max %d characters)." % MAX_NAME_LEN)
    return name


# --------------------------------------------------------------------------
# Resolve helpers
# --------------------------------------------------------------------------

def get_resolve():
    r = globals().get("resolve")
    if r:
        return r
    try:
        return bmd.scriptapp("Resolve")  # noqa: F821 (provided by Resolve)
    except Exception:
        pass
    try:
        return app.GetResolve()  # noqa: F821 (provided by Resolve)
    except Exception:
        pass
    try:
        import DaVinciResolveScript as dvr  # noqa
        return dvr.scriptapp("Resolve")
    except Exception:
        return None


def get_context(resolve):
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject() if pm else None
    if not project:
        raise PipError("No project is open.")
    timeline = project.GetCurrentTimeline()
    if not timeline:
        raise PipError("No timeline is open.")
    return project, timeline


def _num(v):
    try:
        m = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)", str(v))
        f = float(m.group(1)) if m else None
        return f if f and f > 0 else None
    except Exception:
        return None


def frame_size(project, timeline):
    w = h = None
    for src in (timeline, project):
        try:
            w = w or _num(src.GetSetting("timelineResolutionWidth"))
            h = h or _num(src.GetSetting("timelineResolutionHeight"))
        except Exception:
            pass
    return (w or 1920.0, h or 1080.0)


def frame_rate(project, timeline):
    for src in (timeline, project):
        try:
            f = _num(src.GetSetting("timelineFrameRate"))
            if f:
                return f
        except Exception:
            pass
    return 25.0


def tc_to_frames(tc, fps):
    """Timecode string -> frame count. Handles drop-frame (';' separator)."""
    parts = re.split(r"[:;.,]", str(tc).strip())
    if len(parts) < 4:
        raise PipError("Unexpected timecode: %s" % tc)
    h, m, s, f = (int(p) for p in parts[-4:])
    nominal = int(round(fps))
    total = ((h * 60 + m) * 60 + s) * nominal + f
    if ";" in str(tc):
        drop = int(round(fps * 0.066666))  # 2 at 29.97, 4 at 59.94
        minutes = h * 60 + m
        total -= drop * (minutes - minutes // 10)
    return total


def playhead_frame(project, timeline):
    fps = frame_rate(project, timeline)
    cur = timeline.GetCurrentTimecode()
    if not cur:
        raise PipError("Couldn't read the playhead position. Use it from the Edit page.")
    offset = 0
    try:
        start_tc = timeline.GetStartTimecode()
        start_f = timeline.GetStartFrame()
        if start_tc and start_f is not None:
            offset = int(start_f) - tc_to_frames(start_tc, fps)
    except Exception:
        pass
    return tc_to_frames(cur, fps) + offset


def locate(track_items, frame):
    """(index, item, start, end) of the clip covering 'frame' in a track's item
    list (sorted by time), or None. Binary search: a few calls, not one per clip."""
    # Find the last clip that starts at or before 'frame' (reads start frames
    # only), then check once that it hasn't ended before 'frame'.
    lo, hi, best, best_start = 0, len(track_items) - 1, -1, None
    while lo <= hi:
        mid = (lo + hi) // 2
        try:
            start = track_items[mid].GetStart()
        except Exception:
            return None
        if start > frame:
            hi = mid - 1
        else:
            best, best_start = mid, start
            lo = mid + 1
    if best < 0:
        return None
    it = track_items[best]
    try:
        end = it.GetEnd()
    except Exception:
        return None
    return (best, it, best_start, end) if frame < end else None


def item_at(track_items, frame):
    found = locate(track_items, frame)
    return found[1] if found else None


def track_lists(timeline, max_track=None):
    """{track: list of clips}, fetched once per track (the expensive call)."""
    count = int(timeline.GetTrackCount("video") or 0)
    if max_track:
        count = min(count, max_track)
    return {t: (timeline.GetItemListInTrack("video", t) or []) for t in range(1, count + 1)}


def items_at(timeline, frame, max_track=None):
    """{track_number: timeline_item} for video tracks with a clip at 'frame'."""
    found = {}
    for t, lst in track_lists(timeline, max_track).items():
        it = item_at(lst, frame)
        if it is not None:
            found[t] = it
    return found


def track_locked(timeline, t):
    try:
        return bool(timeline.GetIsTrackLocked("video", t))
    except Exception:
        return False


def item_enabled(item):
    return item.GetClipEnabled()


def all_props(item):
    """All Inspector properties in one call (much faster than one call per setting)."""
    try:
        d = item.GetProperty()
        if isinstance(d, dict) and d:
            return d
    except Exception:
        pass
    d = {}
    for key, _ in PROPS:
        try:
            d[key] = item.GetProperty(key)
        except Exception:
            pass
    return d


def capture_item(item, w, h, props=None, enabled=None):
    vals = {}
    props = props if props is not None else all_props(item)
    for key, kind in PROPS:
        v = props.get(key)
        if v is None or isinstance(v, (dict, list)):
            continue
        try:
            if kind == "x":
                v = float(v) / w
            elif kind == "y":
                v = float(v) / h
        except (TypeError, ValueError):
            continue
        vals[key] = v
    en = enabled
    if en is None:
        try:
            en = item.GetClipEnabled()
        except Exception:
            en = None
    if en is not None:
        vals["_enabled"] = bool(en)
    return vals


STATS = {"writes": 0}


def apply_item(item, vals, w, h, props=None, enabled=None):
    """Write stored values to a timeline item. Returns names of settings that failed."""
    failed = []
    now = dict(props) if props is not None else all_props(item)

    def current(key):
        return now.get(key)

    def same(a, b):
        if a is None or b is None:
            return False
        if isinstance(a, bool) or isinstance(b, bool):
            return bool(a) == bool(b)
        try:
            return abs(float(a) - float(b)) < 1e-4
        except (TypeError, ValueError):
            return a == b

    def setp(key, value):
        # Only write what actually changes: fewer calls, and settings Resolve
        # refuses to write (e.g. Anchor Point in Resolve 20) are left alone
        # when they're already right.
        if same(current(key), value):
            return
        STATS["writes"] += 1
        try:
            ok = item.SetProperty(key, value)
        except Exception:
            ok = False
        if ok is False:
            if key not in failed:
                failed.append(key)
        else:
            now[key] = value
            if key == "ZoomX" and now.get("ZoomGang") is True:
                # Linked zoom: Y may have followed X. Check (a cheap read)
                # instead of writing Y again.
                try:
                    now["ZoomY"] = item.GetProperty("ZoomY")
                except Exception:
                    pass

    targets = {}
    for key, kind in PROPS:
        if key not in vals:
            continue
        v = vals[key]
        if kind == "x":
            v = float(v) * w
        elif kind == "y":
            v = float(v) * h
        targets[key] = v

    if "CropRetain" in targets:
        setp("CropRetain", bool(targets["CropRetain"]))
    # If zoom changes, unlink X/Y first so both can be set exactly; the link
    # state is restored at the end.
    zoom_changes = any(k in targets and not same(current(k), targets[k]) for k in ("ZoomX", "ZoomY"))
    square = same(targets.get("ZoomX"), targets.get("ZoomY"))
    if zoom_changes and not square:
        setp("ZoomGang", False)  # X and Y differ: unlink so both can be set
    for key, _ in PROPS:
        if key in ("CropRetain", "ZoomGang") or key not in targets:
            continue
        setp(key, targets[key])
    if "ZoomGang" in targets:
        setp("ZoomGang", bool(targets["ZoomGang"]))
    if "_enabled" in vals:
        is_on = enabled
        if is_on is None:
            try:
                is_on = item.GetClipEnabled()
            except Exception:
                is_on = None
        if is_on is None or bool(is_on) != bool(vals["_enabled"]):
            try:
                ok = item.SetClipEnabled(bool(vals["_enabled"]))
            except Exception:
                ok = False
            STATS["writes"] += 1
            if ok is False:
                failed.append("Clip enabled")
    return failed


def _tracks_str(tracks):
    return ", ".join("V%d" % t for t in sorted(tracks))


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

def action_save(resolve, name, overwrite=False):
    name = clean_name(name)
    project, timeline = get_context(resolve)
    store = load_store()
    idx, existing = find_layout(store, name)
    if existing and not overwrite:
        raise PipError("A layout called '%s' already exists. Pick another name, or use "
                       "Overwrite in Edit Presets to replace it." % name)
    if not existing and len(store["layouts"]) >= MAX_LAYOUTS:
        raise PipError("You already have %d layouts. Delete one first." % MAX_LAYOUTS)

    w, h = frame_size(project, timeline)
    frame = playhead_frame(project, timeline)
    max_track = layout_tracks()
    items = items_at(timeline, frame, max_track)
    if not items:
        raise PipError("No clips under the playhead.")

    tracks = {str(t): capture_item(it, w, h) for t, it in items.items()}
    # An empty spot on a track is saved too: applying the layout disables
    # whatever clip is in that spot.
    count = min(int(timeline.GetTrackCount("video") or 0), max_track)
    gaps = [t for t in range(1, count + 1) if t not in items]
    for t in gaps:
        tracks[str(t)] = {"_gap": True}

    layout = {
        "name": name,
        "tracks": tracks,
        "saved_resolution": [w, h],
        "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if existing:
        store["layouts"][idx] = layout
    else:
        store["layouts"].append(layout)
    save_store(store)
    sync_menu_items(store)
    verb = "Updated" if existing else "Saved"
    msg = "%s '%s' (%s)." % (verb, name, _tracks_str(items))
    if gaps:
        msg += " Empty: %s." % _tracks_str(gaps)
    return msg


def apply_tracks(timeline, tracks, items, w, h, label, what="applied", spans=None):
    """Shared by layouts and "Copy previous segment".
    tracks: {track: stored values or {"_gap": True}}; items: {track: clip under playhead}."""
    targets, missing, locked, emptied = [], [], [], []
    for t in sorted(tracks):
        vals = tracks[t]
        it = items.get(t)
        gap = bool(vals.get("_gap"))
        if gap:
            if it is None:
                continue  # empty here too, nothing to do
            vals = {"_enabled": False}
        if it is None:
            missing.append(t)
        elif track_locked(timeline, t):
            locked.append(t)
        else:
            targets.append((t, it, vals))
            if gap:
                emptied.append(t)
    if not targets:
        raise PipError("No clips under the playhead on the tracks this %s uses." % what)

    # Read each clip once: its settings (skipped for empty spots, which only
    # get disabled) and whether it's enabled. Used for undo and to skip
    # unchanged values.
    snapshots, enabled = {}, {}
    for t, it, vals in targets:
        snapshots[t] = {} if t in emptied else all_props(it)
        try:
            enabled[t] = item_enabled(it)
        except Exception:
            enabled[t] = None

    def span(t, it):  # start/end, reusing values already looked up when we have them
        if spans and t in spans:
            return spans[t]
        return it.GetStart(), it.GetEnd()

    # Remember the current state first, for "Undo last apply"
    undo = {
        "layout": label,
        "timeline": timeline.GetName(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "entries": [{"track": t, "start": span(t, it)[0], "end": span(t, it)[1],
                     "vals": capture_item(it, w, h, snapshots[t], enabled[t])}
                    for t, it, _ in targets],
    }
    _write_json(UNDO_FILE, undo)

    problems = {}
    for t, it, vals in targets:
        failed = apply_item(it, vals, w, h, snapshots[t], enabled[t])
        if failed:
            problems[t] = failed

    return [t for t, _, _ in targets if t not in emptied], emptied, missing, locked, problems


def _report(head, shown, emptied, missing, locked, problems, empty_reason):
    msg = "%s %s." % (head, _tracks_str(shown) if shown else "no clips")
    if emptied:
        msg += " Disabled %s (%s)." % (_tracks_str(emptied), empty_reason)
    if missing:
        msg += " No clip under the playhead on %s." % _tracks_str(missing)
    if locked:
        msg += " Skipped locked %s." % _tracks_str(locked)
    for t, failed in sorted(problems.items()):
        msg += " V%d: could not set %s." % (t, ", ".join(failed))
    return msg


def action_apply(resolve, name):
    project, timeline = get_context(resolve)
    store = load_store()
    _, layout = find_layout(store, name)
    if not layout:
        raise PipError("Layout '%s' not found." % name)

    t0 = time.perf_counter()
    STATS["writes"] = 0
    w, h = frame_size(project, timeline)
    frame = playhead_frame(project, timeline)
    tracks = {int(k): v for k, v in layout.get("tracks", {}).items()}
    items, spans = {}, {}
    for t, lst in track_lists(timeline, max(tracks or [0])).items():
        found = locate(lst, frame)
        if found:
            items[t], spans[t] = found[1], (found[2], found[3])
    t1 = time.perf_counter()
    result = apply_tracks(timeline, tracks, items, w, h, name, "layout", spans)
    log("timing: find %d ms, read+write %d ms (%d changes)" % (
        (t1 - t0) * 1000, (time.perf_counter() - t1) * 1000, STATS["writes"]))
    return _report("Applied '%s' to" % name, *result, empty_reason="empty in this layout")


def action_copy_previous(resolve):
    """Make the segment under the playhead look like the last frame before its cut."""
    t0 = time.perf_counter()
    STATS["writes"] = 0
    project, timeline = get_context(resolve)
    w, h = frame_size(project, timeline)
    frame = playhead_frame(project, timeline)
    lists = track_lists(timeline, layout_tracks())  # each track's clip list, fetched once

    cur = {}
    for t, lst in lists.items():
        found = locate(lst, frame)
        if found:
            cur[t] = found  # (index, item, start, end)
    if not cur:
        raise PipError("No clips under the playhead.")

    # The cut = the latest clip start among the tracks under the playhead
    cut = max(f[2] for f in cur.values())
    try:
        first = timeline.GetStartFrame()
    except Exception:
        first = None
    if first is not None and cut <= first:
        raise PipError("This segment is at the start of the timeline: nothing before it.")

    t1 = time.perf_counter()
    tracks, items, spans = {}, {}, {}
    for t, (idx, it, start, end) in cur.items():
        if start < cut:
            continue  # same clip runs through the cut: already matches
        prev = lists[t][idx - 1] if idx > 0 else None
        # The clip just before this one, if it ends exactly at the cut; otherwise a gap
        if prev is not None and abs(prev.GetEnd() - cut) < 0.5:
            tracks[t] = capture_item(prev, w, h)
        else:
            tracks[t] = {"_gap": True}
        items[t], spans[t] = it, (start, end)
    if not tracks:
        return "Nothing to copy: no track is cut here."

    t2 = time.perf_counter()
    result = apply_tracks(timeline, tracks, items, w, h, "Copy previous segment", "copy", spans)
    t3 = time.perf_counter()
    log("timing: find %d ms, read %d ms, write %d ms (%d changes)" % (
        (t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000, STATS["writes"]))
    return _report("Copied the previous segment to", *result,
                   empty_reason="empty before the cut")


def action_undo(resolve):
    project, timeline = get_context(resolve)
    try:
        with open(UNDO_FILE, "r", encoding="utf-8") as f:
            undo = json.load(f)
    except FileNotFoundError:
        raise PipError("Nothing to undo.")
    if undo.get("timeline") != timeline.GetName():
        raise PipError("The last apply was on timeline '%s'. Open it to undo." % undo.get("timeline"))

    w, h = frame_size(project, timeline)
    restored, lost = [], []
    for e in undo.get("entries", []):
        t = int(e["track"])
        found = locate(timeline.GetItemListInTrack("video", t) or [], e["start"])
        target = None
        if found and abs(found[2] - e["start"]) < 0.5 and abs(found[3] - e["end"]) < 0.5:
            target = found[1]
        if target is None:
            lost.append(t)
            continue
        apply_item(target, e["vals"], w, h)
        restored.append(t)
    try:
        os.remove(UNDO_FILE)
    except Exception:
        pass
    msg = "Undid '%s' on %s." % (undo.get("layout"), _tracks_str(restored)) if restored else "Nothing restored."
    if lost:
        msg += " Couldn't find the clip on %s (was it moved or cut?)." % _tracks_str(lost)
    return msg


def action_rename(old, new):
    new = clean_name(new)
    store = load_store()
    idx, lay = find_layout(store, old)
    if not lay:
        raise PipError("Pick a layout to rename.")
    if new == old:
        return "Same name, nothing to do."
    if find_layout(store, new)[1]:
        raise PipError("A layout called '%s' already exists." % new)
    lay["name"] = new
    save_store(store)
    sync_menu_items(store)
    return "Renamed '%s' to '%s'." % (old, new)


def action_delete(name):
    store = load_store()
    idx, lay = find_layout(store, name)
    if not lay:
        raise PipError("Pick a layout to delete.")
    del store["layouts"][idx]
    save_store(store)
    sync_menu_items(store)
    return "Deleted '%s'." % name


def action_move_to(name, new_index):
    """Put a layout at a given position (0-based); the others shift along."""
    store = load_store()
    idx, lay = find_layout(store, name)
    if not lay:
        raise PipError("Layout '%s' not found." % name)
    new_index = max(0, min(new_index, len(store["layouts"]) - 1))
    if new_index != idx:
        store["layouts"].insert(new_index, store["layouts"].pop(idx))
        save_store(store)
    return "Moved '%s'." % name


def action_move(name, step):
    store = load_store()
    idx, lay = find_layout(store, name)
    if not lay:
        raise PipError("Pick a layout to move.")
    new = idx + step
    if new < 0 or new >= len(store["layouts"]):
        return "Already at the %s." % ("top" if step < 0 else "bottom")
    store["layouts"].insert(new, store["layouts"].pop(idx))
    save_store(store)
    return "Moved '%s'." % name


# --------------------------------------------------------------------------
# Menu items (one small script per layout, for keyboard shortcuts)
# --------------------------------------------------------------------------

def _file_title(name):
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .")
    return t or "Layout"


def _stub_source(action):
    main = main_script_path()
    return (
        STUB_MARKER + " (made by Resolve Layout Manager, rewritten automatically - do not edit)\n"
        "PIP_MAIN = %s\n"
        "_g = dict(globals())\n"
        "_g['PIP_MAIN'] = PIP_MAIN\n"
        "_g['PIP_ACTION'] = %s\n"
        "_g['__name__'] = 'pip_layouts_stub'\n"
        "with open(PIP_MAIN, 'r', encoding='utf-8') as _f:\n"
        "    exec(compile(_f.read(), PIP_MAIN, 'exec'), _g)\n"
    ) % (json.dumps(main), json.dumps(action, ensure_ascii=False))


DEFAULT_EXPORT = os.path.join(os.path.expanduser("~"), "Desktop", "Resolve Layouts.json")
PRE_IMPORT_BACKUP = os.path.join(DATA_DIR, "layouts before import.json")


def export_layouts(path):
    path = os.path.expanduser((path or "").strip())
    if not path:
        raise PipError("Choose a file to export to.")
    if not path.lower().endswith(".json"):
        path += ".json"
    store = load_store()
    if not store["layouts"]:
        raise PipError("There are no layouts to export.")
    _write_json(path, {"app": APP_NAME, "version": VERSION,
                       "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "layouts": store["layouts"]})
    return path, "Exported %d layouts to %s" % (len(store["layouts"]), path)


def import_layouts(path, replace=False):
    path = os.path.expanduser((path or "").strip())
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise PipError("File not found: %s" % path)
    except Exception as e:
        raise PipError("Couldn't read that file (%s)." % e)
    raw = data.get("layouts") if isinstance(data, dict) else None
    valid = [l for l in (raw or []) if isinstance(l, dict) and isinstance(l.get("name"), str)
             and l["name"].strip() and isinstance(l.get("tracks"), dict)]
    if not valid:
        raise PipError("No PiP layouts found in that file.")

    store = load_store()
    _write_json(PRE_IMPORT_BACKUP, store)  # so an import can always be undone by hand
    new = [] if replace else list(store["layouts"])
    added = replaced = skipped = 0
    for lay in valid:
        lay = dict(lay, name=lay["name"].strip()[:MAX_NAME_LEN])
        idx = next((i for i, x in enumerate(new) if x.get("name") == lay["name"]), -1)
        if idx >= 0:
            new[idx] = lay
            replaced += 1
        elif len(new) < MAX_LAYOUTS:
            new.append(lay)
            added += 1
        else:
            skipped += 1
    store["layouts"] = new
    save_store(store)
    sync_menu_items(store)
    if replace:
        msg = "Replaced all layouts with %d from the file." % added
    else:
        msg = "Imported: %d added, %d replaced." % (added, replaced)
    if skipped:
        msg += " %d skipped (the limit is %d layouts)." % (skipped, MAX_LAYOUTS)
    return msg + " Previous layouts kept in 'layouts before import.json'."


SHORTCUTS_FOLDER = "RLM Shortcuts"  # shows as a submenu in Workspace > Scripts


def menu_items_enabled():
    return bool(load_settings().get("menu_items", False))


def _remove_stubs(folder):
    """Delete our generated menu-item scripts (only files carrying our marker)."""
    if not os.path.isdir(folder):
        return
    for fn in os.listdir(folder):
        p = os.path.join(folder, fn)
        if not fn.endswith(".py") or not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                head = f.read(len(STUB_MARKER))
        except Exception:
            continue
        if head == STUB_MARKER:
            try:
                os.remove(p)
            except Exception as e:
                log("Could not remove %s: %s" % (fn, e))


def sync_menu_items(store):
    """Menu items (one small script per layout) exist only so macOS keyboard
    shortcuts can be attached to them. Off by default; when on, they live in a
    subfolder so they appear as one submenu."""
    main_folder = os.path.dirname(main_script_path())
    if not os.path.isdir(main_folder):
        log("Scripts folder not found, menu items not updated: " + main_folder)
        return
    sub = os.path.join(main_folder, SHORTCUTS_FOLDER)
    _remove_stubs(main_folder)  # where versions before 1.13 put them
    old_sub = os.path.join(main_folder, "PiP Layouts Shortcuts")  # 1.13 to 1.16
    _remove_stubs(old_sub)
    try:
        shutil.rmtree(os.path.join(old_sub, "__pycache__"), ignore_errors=True)
        if os.path.isdir(old_sub) and not os.listdir(old_sub):
            os.rmdir(old_sub)
    except Exception:
        pass
    _remove_stubs(sub)
    if not menu_items_enabled():
        try:
            for leftover in ("__pycache__",):
                lp = os.path.join(sub, leftover)
                if os.path.isdir(lp):
                    shutil.rmtree(lp, ignore_errors=True)
            if os.path.isdir(sub) and not os.listdir(sub):
                os.rmdir(sub)
        except Exception:
            pass
        return
    os.makedirs(sub, exist_ok=True)
    wanted = [(STUB_PREFIX + _file_title(l["name"]), ["apply", l["name"]]) for l in store["layouts"]]
    wanted.append((UNDO_STUB_TITLE, ["undo"]))
    wanted.append((COPY_STUB_TITLE, ["copy_prev"]))
    used = set()
    for title, action in wanted:
        base, n = title, 2
        while title.lower() in used:
            title = "%s (%d)" % (base, n)
            n += 1
        used.add(title.lower())
        try:
            with open(os.path.join(sub, title + ".py"), "w", encoding="utf-8") as f:
                f.write(_stub_source(action))
        except Exception as e:
            log("Could not write menu item %s: %s" % (title, e))


# --------------------------------------------------------------------------
# Headless run (from an "RLM - <name>" menu item)
# --------------------------------------------------------------------------

def run_headless(resolve, action):
    try:
        if action[0] == "apply":
            log(action_apply(resolve, action[1]))
        elif action[0] == "undo":
            log(action_undo(resolve))
        elif action[0] == "copy_prev":
            log(action_copy_previous(resolve))
        else:
            log("Unknown action %r" % (action,))
    except PipError as e:
        log(e)
    except Exception:
        log(traceback.format_exc())


# --------------------------------------------------------------------------
# Panel
# --------------------------------------------------------------------------

WRAP_AT = 10  # names longer than this are split over two lines on the buttons


LABEL_STYLE = "QLabel { font-size: 13px; }"
LABEL_FONT_PX, LABEL_LINE_PX = 13, 18
WINDOW_MARGIN_PX = 26  # left + right space inside a panel window


def text_px(text, size):
    """Estimated width of a line of text in pixels. The panel can't ask Qt to
    measure, so this errs on the wide side: a bit too much room is fine,
    too little crops the text."""
    w = 0.0
    for ch in text:
        if ch == " ":
            w += 0.30
        elif ch in "il.,:;'|!()[]":
            w += 0.30
        elif ch in "MWmw@%&":
            w += 0.85
        elif ch.isupper():
            w += 0.70
        elif ch.isdigit():
            w += 0.60
        else:
            w += 0.56
    return int(w * size * 0.92) + 2  # calibrated on Resolve's UI font, plus ~8% margin


def wrap_px(text, max_px, size):
    """Break text into lines that fit max_px (keeps the user's own line breaks)."""
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for word in para.split(" "):
            trial = word if not cur else cur + " " + word
            if cur and text_px(trial, size) > max_px:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        lines.append(cur)
    return lines


def button_text(name):
    """Split a long name over two lines at the space nearest the middle, so the
    button (which can't be narrower than its text) can shrink further."""
    if len(name) <= WRAP_AT or " " not in name.strip():
        return name
    mid = len(name) / 2.0
    spaces = [i for i, c in enumerate(name) if c == " " and 0 < i < len(name) - 1]
    if not spaces:
        return name
    cut = min(spaces, key=lambda i: abs(i - mid))
    return name[:cut].rstrip() + "\n" + name[cut + 1:].lstrip()


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def layout_tracks():
    """How many video tracks (V1..Vn) layouts manage. Default 3."""
    try:
        n = int(load_settings().get("tracks", DEFAULT_TRACKS))
        return max(1, min(n, 20))
    except Exception:
        return DEFAULT_TRACKS


def save_settings(data):
    try:
        _write_json(SETTINGS_FILE, data)
    except Exception as e:
        log("Could not save settings: %s" % e)


COMPACT_STYLE = (
    "QPushButton { background: #2c2d31; color: #d6d6d6; border: 1px solid #45464b;"
    " border-radius: 4px; padding: 2px 3px; font-size: 12px; }"
    "QPushButton:hover { background: #393a40; border-color: #5c5d63; }"
    "QPushButton:pressed { background: #4a4b52; }"
)
FILLER_STYLE = "QPushButton { background: transparent; border: none; }"
# "Copy previous segment" in compact mode: amber outline so it stands out from the tiles
COPY_STYLE = (
    "QPushButton { background: #33291c; color: #f0c27a; border: 1px solid #c98a2e;"
    " border-radius: 4px; padding: 2px 4px; font-size: 13px; font-weight: 500; }"
    "QPushButton:hover { background: #42331f; border-color: #e0a040; }"
    "QPushButton:pressed { background: #523f22; }"
)
SEPARATOR_STYLE = "QLabel { background: #45464b; border: none; }"
HINT_NORMAL = "Put the playhead over a segment, then click a layout."
HINT_EDIT = "Click a preset to select it."
# Edit Presets mode: preset buttons get a dashed outline; the selected one is amber
ARRANGE_STYLE = ("QPushButton { border: 1px dashed #7a7b80; border-radius: 6px; padding: 4px; }"
                 "QPushButton:hover { border-color: #b0b1b6; }")
PICKED_STYLE = ("QPushButton { background: #33291c; color: #f0c27a; border: 1px solid #c98a2e;"
                " border-radius: 6px; padding: 4px; }")
DIALOG_TEXT_STYLE = "QLabel { font-size: 15px; color: #e2e2e2; }"
DIALOG_WIDTH = 320
DIALOG_FONT_PX = 15
DIALOG_LINE_HEIGHT = 21
# Confirm button for destructive questions (Delete)
DANGER_STYLE = (
    "QPushButton { background: #3a2224; color: #f2c4c6; border: 1px solid #8a3b40;"
    " border-radius: 4px; padding: 3px 10px; }"
    "QPushButton:hover { background: #4a2a2d; border-color: #b04a51; }"
    "QPushButton:pressed { background: #5a3236; }"
)
# Small icon buttons (compact window): same colours, no side padding so glyphs fit
ICON_STYLE = (
    "QPushButton { background: #243246; color: #d3e2f5; border: 1px solid #3f5f86;"
    " border-radius: 4px; padding: 0px; font-size: 14px; }"
    "QPushButton:hover { background: #2d3f58; border-color: #5279a8; }"
    "QPushButton:pressed { background: #36506f; }"
)
# Tool ("app") buttons: blue-grey, so they read differently from layout buttons
APP_STYLE = (
    "QPushButton { background: #243246; color: #d3e2f5; border: 1px solid #3f5f86;"
    " border-radius: 4px; padding: 3px 8px; }"
    "QPushButton:hover { background: #2d3f58; border-color: #5279a8; }"
    "QPushButton:pressed { background: #36506f; }"
)


def run_panel(resolve):
    try:
        dispatcher = bmd.UIDispatcher  # noqa: F821 (provided by Resolve)
    except NameError:
        log("Run this from Workspace > Scripts inside DaVinci Resolve Studio.")
        return
    try:
        fusion = globals()["fusion"]  # the one Resolve provides (as in Blackmagic's example)
    except KeyError:
        fusion = resolve.Fusion()
    ui = fusion.UIManager

    # Only one copy of the panel at a time, done the way Blackmagic's own
    # example does it: if the panel's window already exists, bring it to the
    # front and stop here.
    try:
        front = fusion.GetData(FRONT_KEY)
        existing = ui.FindWindow(front) if front else None
    except Exception:
        existing = None
    if existing:
        try:
            existing.Show()
            existing.Raise()
        except Exception:
            pass
        log("Already open: brought the existing panel to the front.")
        return

    # Leftover from 1.34 (the outside quit helper is no longer used)
    try:
        os.remove(os.path.join(DATA_DIR, "quit-helper.js"))
    except Exception:
        pass

    disp = dispatcher(ui)
    run_id = "%x" % int(time.time() * 1000)  # window IDs differ from any earlier run

    def add_window(props, layout):
        return disp.AddWindow(props, layout)

    def mark_front(wid):
        """Note which window is the panel now (normal use only, never at close)."""
        try:
            fusion.SetData(FRONT_KEY, wid)
        except Exception:
            pass

    settings = load_settings()
    if settings.get("mode") == "use":  # name used before v1.7
        settings["mode"] = "compact"
    if settings.get("cols") not in (1, 2, 3):
        settings["cols"] = 1

    def window_flags(panel=False):
        # Tool window: floats above Resolve, hides when you switch to another app.
        flags = {"Tool": True}
        # The main and compact panels don't take keyboard focus, so clicking
        # them leaves the keyboard with Resolve's timeline (holding K for
        # K+J / K+L frame steps needs that). Dialogs and Settings still take
        # focus, so you can type in them.
        if panel:
            flags["WindowDoesNotAcceptFocus"] = True
        return flags

    geoms = settings.setdefault("geometry", {})
    gstate = {"reported": False}

    def saved_geom(key, default):
        g = geoms.get(key)
        if isinstance(g, list) and len(g) == 4 and g[2] > 50 and g[3] > 30:
            return [int(v) for v in g]
        return default

    def _as_rect(v):
        if isinstance(v, dict):
            v = [v[k] for k in sorted(v)]
        v = [float(x) for x in list(v)[:4]]
        if len(v) == 4 and v[2] > 0 and v[3] > 0:
            return [int(round(x)) for x in v]
        return None

    def read_geom(w, wid):
        """Where a window is: [x, y, width, height], or None. Resolve doesn't
        document this, so a few ways are tried; the first that answers wins."""
        tries = []
        for label, get in (("Geometry", lambda: w.Geometry),
                           ("GetGeometry()", lambda: w.GetGeometry()),
                           ("items[win].Geometry", lambda: w.GetItems()[wid].Geometry),
                           ("FrameGeometry", lambda: w.FrameGeometry)):
            try:
                v = get()
                tries.append("%s=%r" % (label, v))
                r = _as_rect(v)
                if r:
                    if not gstate["reported"]:
                        gstate["reported"] = True
                        log("window position read with %s" % label)
                    return r
            except Exception as e:
                tries.append("%s failed (%s)" % (label, e.__class__.__name__))
        if not gstate["reported"]:
            gstate["reported"] = True
            log("Window position could not be read, so it can't be remembered. "
                "Please send this line to Claude: " + "; ".join(tries))
        return None

    def remember_geom(key, w, wid):
        r = read_geom(w, wid)
        if r:
            geoms[key] = r
            settings["geometry"] = geoms
            save_settings(settings)

    state = {"names": [], "confirm_delete": None, "cache": {}, "mode": "edit",
             "edit_shown": False, "compact": None, "compact_key": None, "serial": 0}

    # ------------------------------------------------------------------
    # Edit window. Built once at start, and rebuilt only when its column count
    # changes (it reopens where it was, when Resolve reports window positions).
    # ------------------------------------------------------------------
    class _Ref(object):
        """Stands in for the current edit window, so a rebuilt one can replace it."""
        target = None

        def __getattr__(self, name):
            return getattr(self.target, name)

    win = _Ref()
    items = {}
    estate = {"wid": None}
    if settings.get("edit_cols") not in (1, 2, 3):
        settings["edit_cols"] = 2

    def slots_needed():
        """Button slots for the layouts we have plus one spare row (rounded to whole rows)."""
        try:
            count = len(load_store()["layouts"])
        except PipError:
            count = 0
        n = settings["edit_cols"]
        return min(MAX_LAYOUTS + n, (count // n + 1) * n)

    def build_edit():
        n = settings["edit_cols"]
        estate["slots"] = slots_needed()
        rows = []
        for r in range(estate["slots"] // n):
            rows.append(ui.HGroup({"Weight": 0, "Spacing": 4}, [
                ui.Button({"ID": "Slot%d" % i, "MinimumSize": [60, 28], "Text": ""})
                for i in range(r * n, r * n + n)
            ]))
        app = {"StyleSheet": APP_STYLE}
        combo = {"Weight": 0, "MinimumSize": [64, 24]}
        state["serial"] += 1
        wid = "RLMEdit_%s_%d" % (run_id, state["serial"])
        edit_geom = saved_geom("edit", [120, 120, 460, 0])
        edit_geom = [edit_geom[0], edit_geom[1], edit_geom[2], 120]  # height: fit the content
        estate["width"] = edit_geom[2]
        w = add_window(
            {
                "ID": wid,
                "WindowTitle": "%s %s" % (APP_NAME, VERSION),
                "Geometry": edit_geom,
                "WindowFlags": window_flags(panel=True),
            },
            # Top to bottom: settings-like controls first, the buttons you use most
            # at the bottom, nearest the timeline.
            ui.VGroup({"Spacing": 6}, [
                ui.HGroup({"Weight": 0, "Spacing": 6}, [
                    ui.Label({"Text": "Columns:", "Weight": 0}),
                    ui.ComboBox(dict(combo, ID="EditCols", ToolTip="Columns of layout buttons in this window")),
                    ui.HGap(16),
                    ui.Label({"Text": "Tracks to use:", "Weight": 0}),
                    ui.ComboBox(dict(combo, ID="Tracks",
                                     ToolTip="Layouts save tracks V1 up to this one. Empty spots are saved too.")),
                    ui.HGap(0, 1),
                ]),
                ui.HGroup({"Weight": 0}, [
                    ui.Button(dict(app, ID="Save", Text="Save current…",
                                   ToolTip="Save the clips under the playhead as a new layout")),
                    ui.Button(dict(app, ID="EditPresets", Text="Edit Presets",
                                   ToolTip="Select a preset to move, rename, overwrite or delete it")),
                ]),
                # Edit Presets tools (shown only in Edit Presets mode)
                ui.HGroup({"Weight": 0}, [
                    ui.Button(dict(app, ID="EPMove", Text="Move",
                                   ToolTip="Then click the preset whose place it should take")),
                    ui.Button(dict(app, ID="EPRename", Text="Rename…")),
                    ui.Button(dict(app, ID="EPOverwrite", Text="Overwrite…",
                                   ToolTip="Replace it with the clips under the playhead now")),
                    ui.Button(dict(app, ID="EPDelete", Text="Delete…")),
                ]),
                ui.Label({"ID": "Status", "Text": "", "WordWrap": False, "Weight": 0,
                          "StyleSheet": LABEL_STYLE,
                          "Alignment": {"AlignTop": True, "AlignLeft": True}}),
                ui.VGap(0, 1),  # if you make the window taller, the space goes here
                ui.Label({"Text": "", "Weight": 0, "StyleSheet": SEPARATOR_STYLE,
                          "MinimumSize": [10, 1], "MaximumSize": [16777215, 1]}),
                ui.Label({"ID": "Hint", "Text": "", "WordWrap": False, "Weight": 0,
                          "StyleSheet": LABEL_STYLE}),
                ui.VGroup({"Weight": 0, "Spacing": 4}, rows),
                ui.Label({"ID": "Empty", "Weight": 0, "WordWrap": False, "Text": "",
                          "StyleSheet": LABEL_STYLE}),
                ui.VGap(4),
                ui.Label({"Text": "", "Weight": 0, "StyleSheet": SEPARATOR_STYLE,
                          "MinimumSize": [10, 1], "MaximumSize": [16777215, 1]}),
                ui.VGap(4),
                ui.HGroup({"Weight": 0}, [
                    ui.Button({"ID": "CopyPrev", "Text": "Copy from previous", "StyleSheet": COPY_STYLE,
                               "MinimumSize": [40, 30],
                               "ToolTip": "Make this segment look like the one before the cut"}),
                    ui.Button(dict(app, ID="UndoBig", Text="Undo last apply", MinimumSize=[40, 30])),
                ]),
                ui.HGroup({"Weight": 0}, [
                    ui.Button(dict(app, ID="Compact", Text="Compact mode ▸",
                                   ToolTip="Show only the layout buttons")),
                    ui.Button(dict(app, ID="Settings", Text="Settings…",
                                   ToolTip="Export / import layouts, keyboard shortcut menu items, window")),
                ]),
            ]),
        )
        win.target = w
        estate["wid"] = wid
        items.clear()
        items.update(w.GetItems())
        state["cache"] = {}         # new widgets: nothing set on them yet
        state["edit_shown"] = False
        for k in range(1, 4):
            items["EditCols"].AddItem("%d" % k)
        items["EditCols"].CurrentIndex = n - 1
        for k in range(1, MAX_TRACKS + 1):
            items["Tracks"].AddItem("%d" % k)
        items["Tracks"].CurrentIndex = min(layout_tracks(), MAX_TRACKS) - 1
        bind_edit()  # handlers attached after the drop-downs are filled

    def setw(key, prop, value):
        """Set an edit-window widget property only if it changed."""
        ck = (key, prop)
        if state["cache"].get(ck) == value:
            return False
        state["cache"][ck] = value
        if prop == "Hidden":
            state["reshaped"] = True
        try:
            setattr(items[key], prop, value)
        except Exception:
            pass
        return True

    def edit_text_width():
        g = read_geom(win, estate["wid"])
        return (g[2] if g else estate.get("width", 460)) - WINDOW_MARGIN_PX

    def set_label(key, text):
        """Show text in an edit-window label, broken into lines by the script,
        with the label given the height those lines need (never cropped)."""
        lines = wrap_px(text, edit_text_width(), LABEL_FONT_PX) if text else [""]
        setw(key, "Text", "\n".join(lines))
        setw(key, "MinimumSize", [10, LABEL_LINE_PX * len(lines) + 2])

    def fit_edit_height():
        """Shrink the window to the height its content needs (Qt won't do this
        by itself when parts are hidden). Width and position stay."""
        g = read_geom(win, estate["wid"])
        width = g[2] if g else estate.get("width", 460)
        try:
            win.Resize([int(width), 60])  # Qt stops at the content's minimum height
        except Exception:
            pass

    def layout_edit_grid():
        # Only after the edit window is on screen (hiding earlier confuses the layout)
        if not state["edit_shown"]:
            return
        names = state["names"]
        n = settings["edit_cols"]
        rows_used = -(-len(names) // n)
        for i in range(estate.get("slots", 0)):
            key = "Slot%d" % i
            if i >= rows_used * n:
                setw(key, "Hidden", True)
            elif i < len(names):
                setw(key, "Hidden", False)
                setw(key, "Text", names[i])
                setw(key, "MinimumSize", [text_px(names[i], 13) + 30, 28])  # never crop the name
                setw(key, "Enabled", True)
                if state.get("ep"):
                    setw(key, "StyleSheet", PICKED_STYLE if state.get("sel") == i else ARRANGE_STYLE)
                else:
                    setw(key, "StyleSheet", "")
            else:  # filler next to the last button, keeps widths even
                setw(key, "Hidden", False)
                setw(key, "Text", "")
                setw(key, "Enabled", False)
                setw(key, "StyleSheet", FILLER_STYLE)
        setw("Empty", "Hidden", bool(names))
        if not names:
            set_label("Empty", "No layouts yet. Set one up by hand, then click Save current…")
        ep, sel = bool(state.get("ep")), state.get("sel")
        set_label("Hint", HINT_EDIT if ep else HINT_NORMAL)
        setw("EditPresets", "Text", "Exit Edit Presets" if ep else "Edit Presets")
        setw("EditPresets", "StyleSheet", COPY_STYLE if ep else APP_STYLE)  # amber while editing
        setw("Save", "Hidden", ep)
        for key in ("EPMove", "EPRename", "EPOverwrite", "EPDelete"):
            setw(key, "Hidden", not ep)
            setw(key, "Enabled", sel is not None)
        setw("EPMove", "Text", "Cancel move" if state.get("moving") else "Move")
        try:
            win.RecalcLayout()
        except Exception:
            pass
        if state.pop("reshaped", False):
            fit_edit_height()

    # ------------------------------------------------------------------
    # Compact window: only the layout buttons, built to fit them exactly.
    # Rebuilt only when the layout list or the column count changed.
    # ------------------------------------------------------------------
    def compact_geom(c, w, h):
        """Saved place for the compact window; size remembered per column count."""
        own = geoms.get("compact%d" % c)
        if isinstance(own, list) and len(own) == 4:
            return [int(v) for v in own]
        for k in ("compact1", "compact2", "compact3"):  # same spot, default size
            g = geoms.get(k)
            if isinstance(g, list) and len(g) == 4:
                return [int(g[0]), int(g[1]), w, h]
        return [140, 140, w, h]

    def remember_compact():
        if state["compact"] is not None and state.get("compact_wid"):
            remember_geom("compact%d" % settings["cols"], state["compact"], state["compact_wid"])

    def on_cols_pick(citems):
        n = int(citems["ColsPick"].CurrentIndex) + 1
        if n == settings["cols"]:
            return
        remember_compact()  # keep where the window is
        settings["cols"] = n
        save_settings(settings)
        if state["compact"] is not None:
            state["compact"].Hide()
        state["compact"] = build_compact()
        state["compact_key"] = (n, tuple(state["names"]))
        state["compact"].Show()
        mark_front(state["compact_wid"])

    def build_compact():
        names, c = state["names"], settings["cols"]
        texts = [button_text(n) if c >= 2 else n for n in names]
        tall = any("\n" in t for t in texts)
        bh = 40 if tall else 28
        # Each tile at least as wide as its longest line (12 px text + padding),
        # so the window can't be made narrow enough to crop a name.
        tile_w = max([text_px(line, 12) + 14 for t in texts for line in t.split("\n")] + [40])
        win_w = max(c * tile_w + (c - 1) * 4 + 22, 150)
        buttons = []
        for i in range(-(-len(names) // c) * c):
            if i < len(names):
                buttons.append(ui.Button({"ID": "K%d" % i, "Text": texts[i], "ToolTip": names[i],
                                          "MinimumSize": [tile_w, bh], "StyleSheet": COMPACT_STYLE}))
            else:
                buttons.append(ui.Button({"ID": "K%d" % i, "Text": "", "Enabled": False,
                                          "MinimumSize": [tile_w, bh], "StyleSheet": FILLER_STYLE}))
        rows = [ui.HGroup({"Weight": 0, "Spacing": 4}, buttons[i:i + c])
                for i in range(0, len(buttons), c)]
        icon = {"MinimumSize": [30, 24], "MaximumSize": [36, 26], "StyleSheet": ICON_STYLE}
        state["serial"] += 1
        wid = "RLMCompact_%s_%d" % (run_id, state["serial"])
        n_rows = len(rows)
        cw = add_window(
            {
                "ID": wid,
                "WindowTitle": SHORT_NAME,
                "Geometry": compact_geom(c, win_w, 110 + (bh + 4) * n_rows),
                "WindowFlags": window_flags(panel=True),
            },
            ui.VGroup({"Spacing": 4}, [
                ui.VGroup({"Weight": 0, "Spacing": 4}, rows),
                ui.VGap(0, 1),
                ui.VGap(6),
                ui.Label({"ID": "Sep", "Text": "", "Weight": 0, "StyleSheet": SEPARATOR_STYLE,
                          "MinimumSize": [10, 1], "MaximumSize": [16777215, 1]}),
                ui.VGap(6),
                ui.Button({"ID": "CopyBig", "Text": "Copy Previous", "Weight": 0,
                           "ToolTip": "Copy previous segment: make this segment look like the one before the cut",
                           "MinimumSize": [40, 32], "StyleSheet": COPY_STYLE}),
                ui.HGroup({"Weight": 0, "Spacing": 4}, [
                    ui.HGap(0, 1),
                    ui.ComboBox({"ID": "ColsPick", "Weight": 0, "ToolTip": "Columns",
                                 "MinimumSize": [40, 22], "MaximumSize": [46, 26]}),
                    ui.Button(dict(icon, ID="UndoIcon", Text="↩", ToolTip="Undo last apply")),
                    ui.Button(dict(icon, ID="EditIcon", Text="✎", ToolTip="Back to edit mode")),
                ]),
            ]),
        )
        citems = cw.GetItems()
        for n in (1, 2, 3):
            citems["ColsPick"].AddItem("%d" % n)
        citems["ColsPick"].CurrentIndex = c - 1  # set before the handler is attached
        cw.On.ColsPick.CurrentIndexChanged = guarded(lambda: on_cols_pick(citems))
        for i in range(len(names)):
            getattr(cw.On, "K%d" % i).Clicked = make_apply(i)
        cw.On.UndoIcon.Clicked = guarded(on_undo)
        cw.On.CopyBig.Clicked = guarded(on_copy_prev)
        cw.On.EditIcon.Clicked = guarded(lambda: apply_mode("edit"))
        getattr(cw.On, wid).Close = on_close
        state["compact_wid"] = wid
        return cw

    # ------------------------------------------------------------------

    def set_compact_title(text):
        if state["compact"] is not None:
            try:
                state["compact"].WindowTitle = text
            except Exception:
                pass

    def status(text):
        set_label("Status", text)
        log(text)
        if state["mode"] == "compact":
            warn = "could not" in text or "No clip" in text or "Skipped" in text
            set_compact_title(("⚠ " if warn else "") + text.split(". ")[0].rstrip("."))

    def reset_delete():
        """Close an open question dialog (any other action cancels it)."""
        close_dialog()

    def apply_mode(mode):
        if state.get("ep"):
            set_edit_presets(False)
        if mode == "compact" and not state["names"]:
            mode = "edit"
            status("Save a layout first, then switch to compact mode.")
        state["mode"] = mode
        settings["mode"] = mode
        save_settings(settings)
        if mode == "compact":
            key = (settings["cols"], tuple(state["names"]))
            if state["edit_shown"]:
                remember_geom("edit", win, estate["wid"])
            if state["compact"] is None or state["compact_key"] != key:
                if state["compact"] is not None:
                    remember_compact()
                    state["compact"].Hide()
                state["compact"] = build_compact()
                state["compact_key"] = key
            win.Hide()
            set_compact_title(SHORT_NAME)
            state["compact"].Show()
            mark_front(state["compact_wid"])
        else:
            if state["compact"] is not None:
                remember_compact()
                state["compact"].Hide()
            win.Show()
            mark_front(estate["wid"])
            if not state["edit_shown"]:
                state["edit_shown"] = True
                layout_edit_grid()

    def refresh(select=None):
        try:
            names = [l["name"] for l in load_store()["layouts"]]
        except PipError as e:
            status(str(e))
            names = []
        state["names"] = names
        if state["edit_shown"] and len(names) >= estate.get("slots", 0):
            rebuild_edit()  # no free slot left: add a row (the window stays where it is)
            return
        if state.get("ep"):
            state["sel"] = names.index(select) if select in names else None
        layout_edit_grid()

    def guarded(fn):
        def handler(ev):
            try:
                fn()
            except PipError as e:
                status(str(e))
            except Exception as e:
                status("Error: %s (details in Workspace > Console)" % e)
                log(traceback.format_exc())
        return handler

    def make_apply(i):
        def go():
            reset_delete()
            if i >= len(state["names"]):
                return
            if state.get("ep"):
                preset_click(i)
            else:
                status(action_apply(resolve, state["names"][i]))
        return guarded(go)

    # ---- Small dialog window: a question, an optional text box, OK / Cancel ----
    dstate = {"win": None}

    def close_dialog():
        if dstate["win"] is not None:
            dstate["win"].Hide()
            dstate["win"] = None

    def alert(title, message):
        """A message with just an OK button (used when something can't be done)."""
        ask(title, message, "OK", lambda _value: None, cancel=False)

    def ask(title, message, ok_text, on_ok, text=None, danger=False, cancel=True):
        close_dialog()
        state["serial"] += 1
        wid = "RLMDialog_%s_%d" % (run_id, state["serial"])
        g = read_geom(win, estate["wid"]) if state["edit_shown"] else None
        # Break the question into lines ourselves and reserve their height:
        # Qt's own word wrap under-sizes the label in a small window.
        lines = wrap_px(message, DIALOG_WIDTH - WINDOW_MARGIN_PX, DIALOG_FONT_PX) or [""]
        text_h = DIALOG_LINE_HEIGHT * len(lines) + 6
        h = 24 + text_h + (38 if text is not None else 0) + 12 + 32 + 16
        geo = [g[0] + 30, g[1] + 120, DIALOG_WIDTH, h] if g else [220, 260, DIALOG_WIDTH, h]
        body = [ui.Label({"Text": "\n".join(lines), "WordWrap": False, "Weight": 0,
                          "StyleSheet": DIALOG_TEXT_STYLE, "MinimumSize": [10, text_h],
                          "Alignment": {"AlignTop": True, "AlignLeft": True}})]
        if text is not None:
            body.append(ui.LineEdit({"ID": "DlgText", "Text": text, "Weight": 0, "MinimumSize": [10, 28],
                                     "StyleSheet": "QLineEdit { font-size: 14px; padding: 2px 4px; }"}))
        buttons = [ui.HGap(0, 1)]
        if cancel:
            buttons.append(ui.Button({"ID": "DlgCancel", "Text": "Cancel", "StyleSheet": APP_STYLE,
                                      "Weight": 0}))
        buttons.append(ui.Button({"ID": "DlgOK", "Text": ok_text, "Weight": 0, "MinimumSize": [70, 26],
                                  "StyleSheet": DANGER_STYLE if danger else APP_STYLE}))
        body += [ui.VGap(4), ui.HGroup({"Weight": 0}, buttons)]
        d = add_window({"ID": wid, "WindowTitle": title, "Geometry": geo,
                         "WindowFlags": window_flags()}, ui.VGroup({"Spacing": 8}, body))
        ditems = d.GetItems()

        def ok(ev):
            value = ditems["DlgText"].Text if text is not None else None
            close_dialog()
            try:
                on_ok(value)
            except PipError as e:
                # Make failures impossible to miss: show them in a dialog too
                status(str(e))
                alert("Couldn't do that", str(e))
            except Exception as e:
                status("Error: %s (details in Workspace > Console)" % e)
                log(traceback.format_exc())
                alert("Something went wrong", "%s (details in Workspace > Console)" % e)

        d.On.DlgOK.Clicked = ok
        if cancel:
            d.On.DlgCancel.Clicked = lambda ev: (close_dialog(), status("Cancelled."))
        getattr(d.On, wid).Close = lambda ev: close_dialog()
        dstate["win"] = d
        d.Show()

    # ---- Edit Presets mode: click a preset to select it, then act on it ----
    def set_edit_presets(on):
        close_dialog()
        state["ep"] = on
        state["sel"] = None
        state["moving"] = False
        layout_edit_grid()

    def on_edit_presets():
        if state.get("ep"):
            set_edit_presets(False)
            status("Done editing presets.")
        else:
            set_edit_presets(True)
            status("")

    def selected_name():
        sel = state.get("sel")
        if sel is None or sel >= len(state["names"]):
            raise PipError("Select a preset first.")
        return state["names"][sel]

    def preset_click(i):
        names = state["names"]
        close_dialog()
        if state.get("moving") and state.get("sel") is not None:
            name = names[state["sel"]]
            state["moving"] = False
            if i != state["sel"]:
                action_move_to(name, i)
                refresh(select=name)
                status("Moved '%s' to position %d." % (name, i + 1))
            else:
                layout_edit_grid()
                status("Move cancelled.")
            return
        if state.get("sel") == i:  # click again to deselect
            state["sel"] = None
            layout_edit_grid()
            status("Click a preset to select it.")
            return
        state["sel"] = i
        layout_edit_grid()
        status("Selected '%s'. Move, Rename, Overwrite or Delete it." % names[i])

    def on_ep_rename():
        old = selected_name()
        state["moving"] = False
        layout_edit_grid()

        def do(new):
            msg = action_rename(old, new or "")
            refresh(select=(new or "").strip())
            status(msg)
        ask("Rename preset", "New name for '%s':" % old, "Rename", do, text=old)

    def on_ep_move():
        name = selected_name()
        close_dialog()
        state["moving"] = not state.get("moving")
        layout_edit_grid()
        status("Click the preset whose place '%s' should take (or click it again to cancel)." % name
               if state["moving"] else "Move cancelled.")

    def on_ep_overwrite():
        name = selected_name()
        state["moving"] = False
        layout_edit_grid()

        def do(_):
            msg = action_save(resolve, name, overwrite=True)
            refresh(select=name)
            status(msg)
        ask("Overwrite preset", "Overwrite '%s' with current layout?" % name, "Overwrite", do)

    def on_ep_delete():
        name = selected_name()
        state["moving"] = False
        layout_edit_grid()

        def do(_):
            msg = action_delete(name)
            refresh()
            status(msg)
        ask("Delete preset", "Delete '%s'?" % name, "Delete", do, danger=True)

    def on_undo():
        reset_delete()
        status(action_undo(resolve))

    def on_copy_prev():
        reset_delete()
        status(action_copy_previous(resolve))

    def on_save():
        reset_delete()
        if len(state["names"]) >= MAX_LAYOUTS:
            alert("Can't save", "You already have %d layouts, the most the panel holds. "
                  "Delete one in Edit Presets first." % MAX_LAYOUTS)
            status("You already have %d layouts. Delete one first." % MAX_LAYOUTS)
            return

        def do(name):
            msg = action_save(resolve, name or "")
            refresh(select=clean_name(name or ""))
            status(msg)
        ask("Save layout", "Name for the new layout:", "Save", do, text="")

    def on_tracks():
        n = int(items["Tracks"].CurrentIndex) + 1
        if n != settings.get("tracks"):
            settings["tracks"] = n
            save_settings(settings)
            status("New layouts will save V1 to V%d (empty spots included)." % n)

    # ------------------------------------------------------------------
    # Settings window (built on first use, then just shown / hidden)
    # ------------------------------------------------------------------
    sstate = {"win": None, "items": None, "confirm_replace": False}

    def sstatus(text):
        if sstate["items"] is not None:
            lines = wrap_px(text, 440 - WINDOW_MARGIN_PX, LABEL_FONT_PX) if text else [""]
            sstate["items"]["SStatus"].Text = "\n".join(lines)
            try:
                sstate["items"]["SStatus"].MinimumSize = [10, LABEL_LINE_PX * len(lines) + 2]
            except Exception:
                pass
        log(text)

    def ask_file(saving, title):
        """Resolve's own file dialog, starting where the last export/import was."""
        last = os.path.expanduser(settings.get("last_file") or DEFAULT_EXPORT)
        try:
            chosen = fusion.RequestFile(os.path.dirname(last), os.path.basename(last), {
                "FReqB_Saving": saving, "FReqS_Title": title,
                "FReqS_Filter": "JSON files (*.json)|*.json"})
        except Exception:
            raise PipError("Resolve's file dialog isn't available here.")
        return chosen or None  # None = cancelled

    def remember_path(path):
        settings["last_file"] = path
        save_settings(settings)

    def on_export():
        sstate["confirm_replace"] = False
        sstate["items"]["ImportReplace"].Text = "Import (replace all)"
        path = ask_file(True, "Export PiP layouts")
        if not path:
            return
        path, msg = export_layouts(path)
        remember_path(path)
        sstatus(msg)

    def do_import(replace):
        path = ask_file(False, "Import PiP layouts")
        if not path:
            return
        msg = import_layouts(path, replace=replace)
        remember_path(path)
        refresh()
        sstatus(msg)
        status(msg)

    def on_import_add():
        sstate["confirm_replace"] = False
        sstate["items"]["ImportReplace"].Text = "Import (replace all)"
        do_import(False)

    def on_import_replace():
        if not sstate["confirm_replace"]:
            sstate["confirm_replace"] = True
            sstate["items"]["ImportReplace"].Text = "Sure?"
            sstatus("Click 'Sure?' to replace ALL your layouts with the ones in the file.")
            return
        sstate["confirm_replace"] = False
        sstate["items"]["ImportReplace"].Text = "Import (replace all)"
        do_import(True)

    def on_menu_items():
        on = bool(sstate["items"]["MenuItems"].Checked)
        settings["menu_items"] = on
        save_settings(settings)
        sync_menu_items(load_store())
        sstatus("Menu items added in Workspace > Scripts > %s." % SHORTCUTS_FOLDER if on
                else "Menu items removed. Restart Resolve if they still show in the Scripts menu.")

    def build_settings():
        sw = add_window(
            {
                "ID": "PiPSettingsWin",
                "WindowTitle": APP_NAME + " – Settings",
                "Geometry": saved_geom("settings", [180, 180, 440, 250]),
                "WindowFlags": window_flags(),
            },
            ui.VGroup({"Spacing": 6}, [
                ui.Label({"Text": "<b>Export / import layouts</b>", "Weight": 0}),
                ui.Label({"Text": "Layouts are stored in:", "Weight": 0}),
                ui.LineEdit({"ID": "DataPath", "ReadOnly": True, "Weight": 0,
                             "Text": LAYOUTS_FILE.replace(os.path.expanduser("~"), "~", 1),
                             "ToolTip": "Read only. You can select and copy the path."}),
                ui.HGroup({"Weight": 0}, [
                    ui.Button({"ID": "Export", "Text": "Export…"}),
                    ui.Button({"ID": "ImportAdd", "Text": "Import (add)…",
                               "ToolTip": "Adds the file's layouts. Same name = replaced."}),
                    ui.Button({"ID": "ImportReplace", "Text": "Import (replace all)",
                               "ToolTip": "Your current layouts are swapped for the file's"}),
                ]),
                ui.VGap(6),
                ui.Label({"Text": "<b>Keyboard shortcuts</b>", "Weight": 0}),
                ui.CheckBox({"ID": "MenuItems", "Weight": 0,
                             "Text": "Menu items for keyboard shortcuts",
                             "Checked": menu_items_enabled(),
                             "ToolTip": "Adds a '%s' submenu in Workspace > Scripts" % SHORTCUTS_FOLDER}),
                ui.Label({"ID": "SStatus", "Text": "", "WordWrap": False, "Weight": 1,
                          "StyleSheet": LABEL_STYLE,
                          "Alignment": {"AlignTop": True, "AlignLeft": True}}),
                ui.HGroup({"Weight": 0}, [
                    ui.HGap(0, 1),
                    ui.Button({"ID": "SClose", "Text": "Close", "Weight": 0}),
                ]),
            ]),
        )
        sstate["win"], sstate["items"] = sw, sw.GetItems()

        def sguard(fn):
            def handler(ev):
                try:
                    fn()
                except PipError as e:
                    sstatus(str(e))
                except Exception as e:
                    sstatus("Error: %s (details in Workspace > Console)" % e)
                    log(traceback.format_exc())
            return handler

        sw.On.Export.Clicked = sguard(on_export)
        sw.On.ImportAdd.Clicked = sguard(on_import_add)
        sw.On.ImportReplace.Clicked = sguard(on_import_replace)
        sw.On.MenuItems.Clicked = sguard(on_menu_items)
        def close_settings(ev):  # closing settings never quits the panel
            remember_geom("settings", sw, "PiPSettingsWin")
            sstate["open"] = False
            sw.Hide()
        sw.On.SClose.Clicked = close_settings
        sw.On.PiPSettingsWin.Close = close_settings

    def on_settings():
        reset_delete()
        if sstate["win"] is None:
            build_settings()
        sstate["confirm_replace"] = False
        sstate["items"]["ImportReplace"].Text = "Import (replace all)"
        sstate["items"]["SStatus"].Text = ""
        sstate["open"] = True
        sstate["win"].Show()

    # ---- Closing --------------------------------------------------------
    # When Resolve quits it closes the panel's window itself, then waits for
    # the script to end. Tests (Dec 2026, quit tests A-J) showed the rules:
    #   - in a close event, a window may be hidden and positions read;
    #   - each close event must deal with its own window, or Resolve waits;
    #   - once the event loop has ended, NOTHING may touch any window, or
    #     Resolve hangs half-way through quitting.
    # So all the tidying happens inside the close event, then the loop ends.
    def on_close(ev):
        if state.get("closing"):
            return
        state["closing"] = True
        log("panel window closed")
        try:  # remember where the windows are (reading positions is safe here)
            if state["mode"] == "compact":
                remember_compact()
            else:
                remember_geom("edit", win, estate["wid"])
            if sstate["win"] is not None and sstate.get("open"):
                remember_geom("settings", sstate["win"], "PiPSettingsWin")
        except Exception as e:
            log("positions not saved: %s" % e)
        # Hide the other windows that are on screen (Settings, a question).
        # Hidden windows are left alone: they go away with the script.
        try:
            if sstate["win"] is not None and sstate.get("open"):
                sstate["open"] = False
                sstate["win"].Hide()
            close_dialog()
        except Exception as e:
            log("could not hide a window: %s" % e)
        log("ending the event loop")
        disp.ExitLoop()

    def rebuild_edit(message=None):
        """Recreate the edit window where it is (new column count or more slots)."""
        if state.get("ep"):
            sel_name = state["names"][state["sel"]] if state.get("sel") is not None else None
        else:
            sel_name = None
        visible = state["mode"] == "edit"
        if visible:
            remember_geom("edit", win, estate["wid"])
        old = win.target
        build_edit()
        old.Hide()
        if not visible:
            return  # shown (and laid out) when you switch back to the edit window
        win.Show()
        mark_front(estate["wid"])
        state["edit_shown"] = True
        refresh(select=sel_name)
        if message:
            status(message)

    def on_edit_cols():
        n = int(items["EditCols"].CurrentIndex) + 1
        if n == settings["edit_cols"]:
            return
        if state.get("ep"):
            set_edit_presets(False)
        remember_geom("edit", win, estate["wid"])
        old = win.target
        settings["edit_cols"] = n
        save_settings(settings)
        build_edit()
        old.Hide()
        win.Show()
        mark_front(estate["wid"])
        state["edit_shown"] = True
        refresh()
        status("%d column%s." % (n, "" if n == 1 else "s"))

    def bind_edit():
        for i in range(estate["slots"]):
            getattr(win.On, "Slot%d" % i).Clicked = make_apply(i)
        win.On.EditCols.CurrentIndexChanged = guarded(on_edit_cols)
        win.On.UndoBig.Clicked = guarded(on_undo)
        win.On.CopyPrev.Clicked = guarded(on_copy_prev)
        win.On.Compact.Clicked = guarded(lambda: (reset_delete(), apply_mode("compact")))
        win.On.Save.Clicked = guarded(on_save)
        win.On.EditPresets.Clicked = guarded(on_edit_presets)
        win.On.EPRename.Clicked = guarded(on_ep_rename)
        win.On.EPMove.Clicked = guarded(on_ep_move)
        win.On.EPOverwrite.Clicked = guarded(on_ep_overwrite)
        win.On.EPDelete.Clicked = guarded(on_ep_delete)
        win.On.Tracks.CurrentIndexChanged = guarded(on_tracks)
        win.On.Settings.Clicked = guarded(on_settings)
        getattr(win.On, estate["wid"]).Close = on_close

    # Make sure the menu items exist (e.g. after copying layouts.json from another Mac)
    try:
        sync_menu_items(load_store())
    except Exception as e:
        log("Menu items not updated: %s" % e)

    build_edit()
    refresh()
    apply_mode("compact" if settings.get("mode") == "compact" else "edit")
    log("panel open (version %s)" % VERSION)
    disp.RunLoop()
    # The loop has ended. Don't touch any window from here on: if Resolve is
    # quitting, doing so makes it hang (quit test E). Only the log file.
    log("panel script finished")


# --------------------------------------------------------------------------

def main():
    resolve = get_resolve()
    if not resolve:
        log("Could not connect to DaVinci Resolve.")
        return
    action = globals().get("PIP_ACTION")
    if action:
        run_headless(resolve, action)
    else:
        run_panel(resolve)


if not os.environ.get("PIP_LAYOUTS_NO_AUTORUN"):
    main()
