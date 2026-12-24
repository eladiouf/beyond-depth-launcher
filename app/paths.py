"""Chemins d'installation, dossiers Windows connus et configuration locale."""
from __future__ import annotations

import ctypes
import getpass
import json
import os
import re
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from . import sources


def resource_path(rel: str) -> Path:
    """Chemin d'une ressource embarquée (PyInstaller --onefile ou source)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / rel
    return Path(__file__).resolve().parent.parent / rel


def get_install_dir() -> Path:
    override = os.environ.get("BEYOND_DEPTH_DIR")
    if override:
        return Path(override).expanduser()
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "BeyondDepth"


def _known_folder(guid: str) -> Path | None:
    """Résout un dossier connu Windows (gère OneDrive/redirections)."""
    if os.name != "nt":
        return None
    try:
        from uuid import UUID

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        u = UUID(guid)
        g = GUID(u.time_low, u.time_mid, u.time_hi_version,
                 (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        p = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p))
        if hr == 0 and p.value:
            result = Path(p.value)
            ctypes.windll.ole32.CoTaskMemFree(p)
            return result
    except Exception:  # noqa: BLE001
        pass
    return None


FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
FOLDERID_PROGRAMS = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"


def desktop_dir() -> Path:
    return _known_folder(FOLDERID_DESKTOP) or Path.home() / "Desktop"


def start_menu_programs_dir() -> Path:
    return _known_folder(FOLDERID_PROGRAMS) or (Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs")


def config_path(install_dir: Path) -> Path:
    return install_dir / "config.json"


def load_config(install_dir: Path) -> dict:
    p = config_path(install_dir)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {}


def save_config(install_dir: Path, data: dict) -> None:
    install_dir.mkdir(parents=True, exist_ok=True)
    p = config_path(install_dir)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def launcher_dir(install_dir: Path) -> Path:
    return install_dir / "Launcher"


def java_dir(install_dir: Path) -> Path:
    return install_dir / "Java"


def game_dir(install_dir: Path) -> Path:
    return launcher_dir(install_dir) / "instances" / sources.INSTANCE_ID / "minecraft"


def launcher_exe(install_dir: Path) -> Path:
    return launcher_dir(install_dir) / "freesmlauncher.exe"


def java_selection_path(install_dir: Path) -> Path:
    return install_dir / "cache" / "java.json"


def load_java_selection(install_dir: Path) -> dict:
    p = java_selection_path(install_dir)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_java_selection(install_dir: Path, data: dict) -> None:
    p = java_selection_path(install_dir)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def installed_exe(install_dir: Path) -> Path:
    return install_dir / "BeyondDepth.exe"


def is_installed(install_dir: Path) -> bool:
    cfg = load_config(install_dir)
    return bool(cfg.get("username")) and launcher_exe(install_dir).is_file() and game_dir(install_dir).is_dir()


def default_username() -> str:
    """Pseudo hors-ligne par défaut, dérivé du nom Windows et nettoyé."""
    raw = ""
    try:
        raw = getpass.getuser()
    except Exception:  # noqa: BLE001
        pass
    if not raw:
        raw = os.environ.get("USERNAME", "")
    clean = re.sub(r"[^A-Za-z0-9_]", "", raw)
    if len(clean) < 3:
        clean = (clean + "Player")[:12]
    return clean[:16]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def child_env() -> dict:
    """Environnement pour lancer un processus enfant (Freesm, autre BeyondDepth.exe).

    Supprime les variables internes de PyInstaller onefile (_PYI_*, _MEIPASS*) : sinon un
    processus BeyondDepth.exe lancé depuis un autre (ex. pré-lancement Freesm) réutilise
    le dossier _MEI du parent, que le parent supprime en sortant -> « Failed to load Python DLL ».
    """
    env = os.environ.copy()
    for k in list(env.keys()):
        ku = k.upper()
        if ku.startswith("_PYI") or ku.startswith("_MEIPASS"):
            env.pop(k, None)
        elif ku in ("TCL_LIBRARY", "TK_LIBRARY", "SSL_CERT_FILE", "SSL_CERT_DIR") and "_MEI" in str(env.get(k, "")).upper():
            env.pop(k, None)
    # PyInstaller onefile ajoute son dossier temporaire _MEI au PATH : un enfant (Freesm,
    # autre BeyondDepth.exe) y chargerait VCRUNTIME140.dll et empêcherait la suppression du
    # dossier _MEI à la sortie du parent (« Failed to remove temporary directory »).
    for path_key in ("PATH", "Path", "LD_LIBRARY_PATH"):
        if path_key in env and isinstance(env[path_key], str):
            parts = env[path_key].split(os.pathsep)
            env[path_key] = os.pathsep.join(p for p in parts if "_MEI" not in p.upper())
    return env
