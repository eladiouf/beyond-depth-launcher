"""Génération / fusion de la configuration Freesm, du compte hors-ligne et des raccourcis."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import paths, servers, sources


def ensure_launcher_runtime(launcher: Path) -> None:
    """Copie VCRUNTIME140*.dll à côté de freesmlauncher.exe.

    Évite que Freesm (lancé par BeyondDepth.exe, un exe PyInstaller onefile) ne charge ces
    DLL depuis le dossier temporaire _MEI du parent, ce qui empêche sa suppression à la
    sortie (« Failed to remove temporary directory »).
    """
    launcher = Path(launcher)
    if not launcher.is_dir():
        return
    candidates: list[Path] = []
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        candidates.append(Path(mei))
    sysroot = os.environ.get("SystemRoot", r"C:\Windows")
    candidates.append(Path(sysroot) / "System32")
    for name in ("vcruntime140.dll", "vcruntime140_1.dll"):
        dest = launcher / name
        try:
            if dest.is_file() and dest.stat().st_size > 50000:
                continue
        except OSError:
            pass
        for src_dir in candidates:
            src = src_dir / name
            try:
                if src.is_file() and src.resolve() != dest.resolve():
                    shutil.copy2(src, dest)
                    break
            except OSError:
                continue


def offline_uuid(username: str) -> str:
    """UUID hors-ligne Minecraft (UUID v3, MD5 de 'OfflinePlayer:<pseudo>')."""
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return digest.hex()


def _ini_escape(value: str) -> str:
    return value.replace("\n", " ").replace("\r", " ")


def _upsert_ini(path: Path, updates: dict[str, str], missing_only: tuple[str, ...] = ()) -> None:
    """Met à jour uniquement les clés gérées dans [General], sans toucher aux autres réglages.

    Les clés listées dans `missing_only` ne sont ajoutées que si elles sont absentes
    (pour préserver un choix fait par le joueur, ex. la langue).
    """
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    general_idx = None
    for i, line in enumerate(lines):
        if line.strip().lower() == "[general]":
            general_idx = i
            break
    if general_idx is None:
        # Fichier absent ou sans section [General] : on place [General] en tête.
        lines = ["[General]"] + [l for l in lines if l.strip()]
        general_idx = 0
    end = len(lines)
    for i in range(general_idx + 1, len(lines)):
        if lines[i].strip().startswith("["):
            end = i
            break
    for key, value in updates.items():
        if key in missing_only and any(re.match(rf"^\s*{re.escape(key)}\s*=", lines[i]) for i in range(general_idx + 1, end)):
            continue
        pat = re.compile(rf"^\s*{re.escape(key)}\s*=")
        found = None
        for i in range(general_idx + 1, end):
            if pat.match(lines[i]):
                found = i
                break
        if found is not None:
            lines[found] = f"{key}={value}"
        else:
            # insère avant la section suivante / à la fin
            insert_at = end
            while insert_at > general_idx + 1 and not lines[insert_at - 1].strip():
                insert_at -= 1
            lines.insert(insert_at, f"{key}={value}")
            end += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def write_freesm_config(install_dir: Path) -> None:
    """Fusionne les réglages nécessaires dans freesmlauncher.cfg sans écraser les autres."""
    launcher = paths.launcher_dir(install_dir)
    launcher.mkdir(parents=True, exist_ok=True)
    java_sel = paths.load_java_selection(install_dir)
    java_exe = Path(java_sel.get("java_exe", "")) if java_sel.get("java_exe") else None
    if not (java_exe and java_exe.is_file()):
        java_exe = paths.java_dir(install_dir) / "bin" / "javaw.exe"
    javaw = java_exe.as_posix()
    updates = {
        "Language": "fr_FR",
        "UseSystemLocale": "false",
        "FlameKeyShouldBeFetchedOnStartup": "false",
        "IgnoreJavaWizard": "true",
        "AutomaticJavaDownload": "false",
        "AutomaticJavaSwitch": "false",
        "UserAskedAboutAutomaticJavaDownload": "true",
        "JavaPath": _ini_escape(javaw),
        "MinMemAlloc": str(sources.MIN_MEM_MB),
        "MaxMemAlloc": str(sources.MAX_MEM_MB),
        "UseElySkins": "3",
        "SelectedInstance": sources.INSTANCE_ID,
        "ShowConsoleOnError": "true",
    }
    _upsert_ini(launcher / "freesmlauncher.cfg", updates, missing_only=("Language", "UseSystemLocale"))
    # portable.txt est déjà dans l'archive Freesm ; on s'assure qu'il est présent.
    pt = launcher / "portable.txt"
    if not pt.exists():
        pt.write_text("Portable mode\n", encoding="utf-8")


def _new_offline_account(username: str) -> dict:
    return {
        "type": "Offline",
        "ygg": {
            "iat": int(time.time()),
            "token": "0",
            "extra": {
                "userName": username,
                "clientToken": uuid.uuid4().hex,
            },
        },
        "profile": {
            "id": offline_uuid(username),
            "name": username,
            "skin": {"id": "", "url": "", "variant": "CLASSIC"},
            "capes": [],
        },
        "active": True,
    }


def write_accounts_json(install_dir: Path, username: str, preserve_existing: bool = True) -> bool:
    """Crée le compte hors-ligne. Retourne True si le fichier a été modifié.

    Si `accounts.json` existe déjà avec un compte hors-ligne du même pseudo, le fichier
    n'est PAS touché (les comptes Ely.by / Microsoft et jetons ajoutés par le joueur sont
    conservés). Si le pseudo change, seul le compte Offline est remplacé.
    """
    launcher = paths.launcher_dir(install_dir)
    launcher.mkdir(parents=True, exist_ok=True)
    path = launcher / "accounts.json"
    if preserve_existing and path.is_file():
        try:
            root = json.loads(path.read_text(encoding="utf-8"))
            accounts = root.get("accounts")
            if isinstance(accounts, list):
                offline_idx = next(
                    (i for i, a in enumerate(accounts) if isinstance(a, dict) and a.get("type") == "Offline"),
                    None,
                )
                if offline_idx is not None:
                    cur = accounts[offline_idx]
                    if ((cur.get("profile") or {}).get("name")) == username:
                        return False  # installation déjà configurée : on ne touche à rien
                    accounts[offline_idx] = _new_offline_account(username)
                    for i, a in enumerate(accounts):
                        if isinstance(a, dict):
                            a["active"] = (i == offline_idx)
                    root["accounts"] = accounts
                    root.setdefault("formatVersion", 3)
                    path.write_text(json.dumps(root, ensure_ascii=False, indent=2), encoding="utf-8")
                    return True
                # Aucun compte hors-ligne (ex. seulement Ely.by) : on l'ajoute sans écraser.
                clean = [a for a in accounts if isinstance(a, dict)]
                for a in clean:
                    a["active"] = False
                clean.append(_new_offline_account(username))
                root["accounts"] = clean
                root.setdefault("formatVersion", 3)
                path.write_text(json.dumps(root, ensure_ascii=False, indent=2), encoding="utf-8")
                return True
        except Exception:  # noqa: BLE001
            pass
    root = {"formatVersion": 3, "accounts": [_new_offline_account(username)]}
    path.write_text(json.dumps(root, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def write_instance(install_dir: Path) -> None:
    """Fusionne les réglages de l'instance Beyond Depth sans écraser ses options."""
    launcher = paths.launcher_dir(install_dir)
    inst = launcher / "instances" / sources.INSTANCE_ID
    mc = inst / "minecraft"
    mc.mkdir(parents=True, exist_ok=True)
    icons = launcher / "icons"
    icons.mkdir(exist_ok=True)
    icon_src = paths.resource_path("assets/icon_256.png")
    if icon_src.is_file():
        shutil.copyfile(icon_src, icons / "BeyondDepth.png")

    exe = paths.installed_exe(install_dir).as_posix()
    # QSettings écrit les guillemets sous la forme \" dans les fichiers INI.
    prelaunch = f'\\"{exe}\\" --sync'
    updates = {
        "InstanceType": "OneSix",
        "name": sources.INSTANCE_NAME,
        "icon": "BeyondDepth",
        "OverrideMemory": "true",
        "MinMemAlloc": str(sources.MIN_MEM_MB),
        "MaxMemAlloc": str(sources.MAX_MEM_MB),
        "OverrideCommands": "true",
        "PreLaunchCommand": prelaunch,
    }
    _upsert_ini(inst / "instance.cfg", updates)

    mmc = {
        "components": [
            {"important": True, "uid": "net.minecraft", "version": sources.PACK_MC},
            {"uid": "net.minecraftforge", "version": sources.PACK_FORGE},
        ],
        "formatVersion": 1,
    }
    (inst / "mmc-pack.json").write_text(json.dumps(mmc, indent=4), encoding="utf-8")


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def create_shortcut(lnk_path: Path, target: Path, arguments: str = "", working_dir: Path | None = None, icon: Path | None = None, description: str = "") -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    wd = str(working_dir or target.parent)
    ic = f"{icon or target},0"
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + _ps_quote(str(lnk_path)) + ");"
        "$s.TargetPath=" + _ps_quote(str(target)) + ";"
        "$s.Arguments=" + _ps_quote(arguments) + ";"
        "$s.WorkingDirectory=" + _ps_quote(wd) + ";"
        "$s.IconLocation=" + _ps_quote(ic) + ";"
        "$s.Description=" + _ps_quote(description) + ";"
        "$s.Save()"
    )
    encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        check=True, capture_output=True, creationflags=flags, timeout=30,
    )


def create_shortcuts(install_dir: Path) -> list[Path]:
    if os.environ.get("BEYOND_DEPTH_NO_SHORTCUTS") == "1":
        return []
    exe = paths.installed_exe(install_dir)
    made: list[Path] = []
    for base in (paths.desktop_dir(), paths.start_menu_programs_dir()):
        try:
            lnk = base / "Beyond Depth.lnk"
            create_shortcut(
                lnk, exe, "--play", exe.parent, exe,
                "Beyond Depth — vérifie les mods et lance le jeu",
            )
            made.append(lnk)
        except Exception:  # noqa: BLE001
            continue
    return made


def configure_all(install_dir: Path, username: str) -> dict:
    """Configure Freesm sans réinstaller : fusionne les réglages et préserve les comptes."""
    write_freesm_config(install_dir)
    accounts_changed = write_accounts_json(install_dir, username, preserve_existing=True)
    write_instance(install_dir)
    ensure_launcher_runtime(paths.launcher_dir(install_dir))
    servers.ensure_default_servers(paths.game_dir(install_dir))
    shortcuts = create_shortcuts(install_dir)
    cfg = paths.load_config(install_dir)
    java_sel = paths.load_java_selection(install_dir)
    cfg.update({
        "username": username,
        "install_dir": str(install_dir),
        "pack_version": sources.PACK_VERSION,
        "mc_version": sources.PACK_MC,
        "loader": f"forge-{sources.PACK_FORGE}",
        "launcher": f"Freesm {sources.FREESM_VERSION}",
        "app_version": sources.APP_VERSION,
        "java_source": java_sel.get("source", "portable"),
        "java_version": java_sel.get("version", "17"),
        "java_exe": java_sel.get("java_exe", ""),
        "installed_at": cfg.get("installed_at") or paths.utc_now(),
        "updated_at": paths.utc_now(),
        "manifest_url": sources.MANIFEST_URL,
    })
    paths.save_config(install_dir, cfg)
    return {"shortcuts": [str(s) for s in shortcuts], "config": cfg, "accounts_changed": accounts_changed}
