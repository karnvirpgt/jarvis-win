"""Launch installed apps: built-in Windows apps, Start Menu shortcuts, then Microsoft Store apps."""

from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import difflib
from functools import cache
import json
import os
from pathlib import Path
import re
import subprocess

import jarvis_win_tools as win

# Spoken name -> (program in the Windows folder, its argument).
_THIS_PC = ("explorer.exe", "shell:MyComputerFolder")
SPECIAL = {
    "this pc": _THIS_PC,
    "my computer": _THIS_PC,
    "recycle bin": ("explorer.exe", "shell:RecycleBinFolder"),
    "task manager": (r"System32\taskmgr.exe", ""),
}
BUILT_IN = {
    "notepad": "notepad.exe",
    "calc": "calc.exe",
    "calculator": "calc.exe",
    "explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "mspaint": "mspaint.exe",
    "paint": "mspaint.exe",
}


def start_menus():
    return [Path(os.environ[name], r"Microsoft\Windows\Start Menu\Programs")
            for name in ("ProgramData", "APPDATA") if os.environ.get(name)]


def shortcuts():
    """Every Start Menu shortcut except uninstallers, which must never start by a loose name match."""
    found = []
    for menu in start_menus():
        for parent, _dirs, files in os.walk(menu):
            for name in files:
                path = Path(parent, name)
                if path.suffix.lower() in {".lnk", ".url"} and "uninstall" not in path.stem.casefold():
                    found.append(path)
    return found


@cache
def store_apps():
    """Store apps as {name: AppID}. Asked once per session, because PowerShell takes about a second.

    A failure raises and is not cached, so the next request tries again.
    """
    shell = Path(os.environ["SystemRoot"], r"System32\WindowsPowerShell\v1.0\powershell.exe")
    script = ("$ErrorActionPreference = 'Stop'; [Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)")
    done = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                          encoding="utf-8", timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    if done.returncode:
        raise RuntimeError(f"Get-StartApps failed with exit code {done.returncode}: {done.stderr.strip()}")
    # Only packaged apps have "!" in the AppID. The rest are the shortcuts that shortcuts() already covers.
    return {app["Name"]: app["AppID"] for app in json.loads(done.stdout)
            if "!" in app["AppID"] and "uninstall" not in app["Name"].casefold()}


def _best(name, titles):
    """Exact name first, then whole-word matches, then any substring. The shortest name wins a tie.

    Whole words matter: by length alone, "obs" would open Obsidian instead of OBS Studio.
    """
    word = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)")
    ranked = []
    for title in titles:
        stem = title.casefold()
        if name in stem:
            rank = 0 if stem == name else 1 if word.search(stem) else 2
            ranked.append((rank, len(stem), stem, title))
    return min(ranked)[-1] if ranked else None


def _closest(name, titles):
    stems = {title.casefold(): title for title in titles}
    words = [word for word in name.split() if len(word) > 2]
    shared = sorted((stem for stem in stems if any(word in stem for word in words)), key=len)
    similar = difflib.get_close_matches(name, stems, n=5, cutoff=0.5)
    return [stems[stem] for stem in dict.fromkeys(shared + similar)][:5]


@contextmanager
def shell_link():
    """Yield the Windows shortcut object as (IShellLinkW, IPersistFile)."""
    ptr = c.c_void_p
    link, file = ptr(), ptr()
    win._hr(win._api(win._ole, "CoInitializeEx", c.c_long, ptr, w.DWORD)(None, 2))
    try:
        cls = win._guid("00021401-0000-0000-C000-000000000046")
        iid = win._guid("000214F9-0000-0000-C000-000000000046")
        create = win._api(win._ole, "CoCreateInstance", c.c_long, ptr, ptr, w.DWORD, ptr, c.POINTER(ptr))
        win._hr(create(cls, None, 1, iid, c.byref(link)))
        iid = win._guid("0000010B-0000-0000-C000-000000000046")
        win._hr(win._com(link, 0, c.c_long, ptr, c.POINTER(ptr))(link, iid, c.byref(file)))
        yield link, file
    finally:
        for obj in (file, link):
            if obj:
                win._com(obj, 2, w.ULONG)(obj)
        win._api(win._ole, "CoUninitialize", None)()


def link_target(path):
    """Return the file a .lnk points to, or "" for shell items such as Control Panel."""
    buffer = c.create_unicode_buffer(1024)
    with shell_link() as (link, file):
        win._hr(win._com(file, 5, c.c_long, w.LPCWSTR, w.DWORD)(file, str(path), 0))
        read = win._com(link, 3, c.c_long, w.LPWSTR, c.c_int, c.c_void_p, w.DWORD)
        win._hr(read(link, buffer, len(buffer), None, 0))
    return os.path.expandvars(buffer.value)


def _built_in(name):
    """Full path of a built-in app. Paint is a Store alias, which only lexists() can see."""
    if name not in BUILT_IN:
        return None
    root = os.environ["SystemRoot"]
    folders = [Path(root, "System32"), Path(root)]
    if local := os.environ.get("LOCALAPPDATA"):
        folders.append(Path(local, r"Microsoft\WindowsApps"))
    return next((folder / BUILT_IN[name] for folder in folders if os.path.lexists(folder / BUILT_IN[name])), None)


def launch_app(query):
    name = " ".join(query.split()).strip(" .,!?\"'").casefold()
    if not name:
        return "Say which app to launch. Nothing was launched."
    if name == "settings":
        os.startfile("ms-settings:")
        return "Launched Windows Settings."
    if name in SPECIAL:
        program, argument = SPECIAL[name]
        os.startfile(Path(os.environ["SystemRoot"], program), "open", argument)
        return f"Launched {name.title().replace('Pc', 'PC')}."
    # An exact built-in name wins, so "notepad" is not Notepad++ and "cmd" is not Git CMD.
    if program := _built_in(name):
        os.startfile(program)
        return f"Launched {program.stem}."
    # Reversed, so the first path in sort order wins when two menus hold the same name.
    paths = {path.stem: path for path in sorted(shortcuts(), reverse=True)}
    if title := _best(name, paths):
        path = paths[title]
        # Windows shows a blocking "Missing Shortcut" box for a dead link, so check first.
        target = link_target(path) if path.suffix.lower() == ".lnk" else ""
        if target and not os.path.lexists(target):
            return f"Not launched. The Start Menu shortcut {title} points to a missing file: {target}"
        os.startfile(path)
        return f"Launched {title}."
    apps = store_apps()
    if title := _best(name, apps):
        os.startfile(Path(os.environ["SystemRoot"], "explorer.exe"), "open", rf"shell:AppsFolder\{apps[title]}")
        return f"Launched {title}."
    closest = ", ".join(_closest(name, [*paths, *apps])) or "none"
    return f"App not found: {query.strip()}. Nothing was launched. Closest app names: {closest}."
