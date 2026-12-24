"""Génération de la configuration Freesm, du compte hors-ligne et des raccourcis."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from . import paths, sources


def offline_uuid(username: str) -> str:
    """UUID hors-ligne Minecraft (UUID v3, MD5 de 'OfflinePlayer:<pseudo>')."""
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return digest.hex()


def _ini_escape(value: str) -> str:
    return value.replace("\n", " ").replace("\r", " ")


def write_freesm_config(install_dir: Path) -> None:
    launcher = paths.launcher_dir(install_dir)
    launcher.mkdir(parents=True, exist_ok=True)
    javaw = (paths.java_dir(install_dir) / "bin" / "javaw.exe").as_posix()
    cfg = [
        "[General]",
        "Language=fr_FR",
        "UseSystemLocale=false",
        "FlameKeyShouldBeFetchedOnStartup=false",
        "IgnoreJavaWizard=true",
        "AutomaticJavaDownload=false",
        "AutomaticJavaSwitch=false",
        "UserAskedAboutAutomaticJavaDownload=true",
        f"JavaPath={_ini_escape(javaw)}",
        f"MinMemAlloc={sources.MIN_MEM_MB}",
        f"MaxMemAlloc={sources.MAX_MEM_MB}",
        "UseElySkins=3",
        f"SelectedInstance={sources.INSTANCE_ID}",
        "ShowConsoleOnError=true",
        "",
    ]
    (launcher / "freesmlauncher.cfg").write_text("\n".join(cfg), encoding="utf-8")
    # portable.txt est déjà dans l'archive Freesm ; on s'assure qu'il est présent.
    pt = launcher / "portable.txt"
    if not pt.exists():
        pt.write_text("Portable mode\n", encoding="utf-8")


def write_accounts_json(install_dir: Path, username: str) -> None:
    launcher = paths.launcher_dir(install_dir)
    now = int(time.time())
    account = {
        "type": "Offline",
        "ygg": {
            "iat": now,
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
    root = {"formatVersion": 3, "accounts": [account]}
    (launcher / "accounts.json").write_text(json.dumps(root, ensure_ascii=False, indent=2), encoding="utf-8")


def write_instance(install_dir: Path) -> None:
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
    instance_cfg = [
        "[General]",
        "InstanceType=OneSix",
        f"name={sources.INSTANCE_NAME}",
        "icon=BeyondDepth",
        "OverrideMemory=true",
        f"MinMemAlloc={sources.MIN_MEM_MB}",
        f"MaxMemAlloc={sources.MAX_MEM_MB}",
        "OverrideCommands=true",
        f'PreLaunchCommand="{exe}" --sync',
        "",
    ]
    (inst / "instance.cfg").write_text("\n".join(instance_cfg), encoding="utf-8")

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
    """Écrit toute la configuration Freesm + raccourcis + config d'installation."""
    write_freesm_config(install_dir)
    write_accounts_json(install_dir, username)
    write_instance(install_dir)
    shortcuts = create_shortcuts(install_dir)
    cfg = paths.load_config(install_dir)
    cfg.update({
        "username": username,
        "install_dir": str(install_dir),
        "pack_version": sources.PACK_VERSION,
        "mc_version": sources.PACK_MC,
        "loader": f"forge-{sources.PACK_FORGE}",
        "launcher": f"Freesm {sources.FREESM_VERSION}",
        "installed_at": cfg.get("installed_at") or paths.utc_now(),
        "updated_at": paths.utc_now(),
        "manifest_url": sources.MANIFEST_URL,
    })
    paths.save_config(install_dir, cfg)
    return {"shortcuts": [str(s) for s in shortcuts], "config": cfg}
