"""Étapes d'installation : Java 17 portable, Freesm Launcher, pack, configuration."""
from __future__ import annotations

import os
import shutil
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable

import requests

from . import freesm_setup, java_detect, net, paths, sources
from .sync import PackUpdater

STEP_TITLES = [
    "Java 17",
    "Freesm Launcher",
    "Pack Beyond Depth",
    "Configuration & raccourcis",
]
WEIGHTS = [0.16, 0.08, 0.66, 0.10]

# (début, fin) de chaque étape dans la barre globale
_STARTS = [sum(WEIGHTS[:i]) for i in range(len(WEIGHTS))]

Emit = Callable[[dict], None]


def _step_event(index: int, state: str, detail: str = "") -> dict:
    return {"type": "step", "index": index, "state": state, "detail": detail}


def _progress(index: int, step_fraction: float, text: str, title: str = "") -> dict:
    frac = max(0.0, min(1.0, step_fraction))
    overall = _STARTS[index] + WEIGHTS[index] * frac
    return {"type": "progress", "step": index, "step_fraction": frac, "overall": overall, "text": text, "title": title}


def _safe_extract_zip(zip_path: Path, dest: Path, strip_first: bool = False, progress: Callable[[float], None] | None = None,
                      cancel_event: threading.Event | None = None) -> int:
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        total = max(1, len(infos))
        for n, info in enumerate(infos, start=1):
            if cancel_event is not None and cancel_event.is_set():
                raise net.CancelledError()
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p and p != "."]
            if strip_first:
                parts = parts[1:]
            if not parts or any(p == ".." for p in parts) or ":" in info.filename:
                continue
            target = (dest_resolved / Path(*parts)).resolve()
            if not str(target).lower().startswith(str(dest_resolved).lower() + os.sep):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)
            if progress and (n % 25 == 0 or n == total):
                progress(n / total)
    return total


def _resolve_java_asset() -> dict:
    """Retourne l'archive JRE 17 à utiliser (version épinglée, sinon API Adoptium)."""
    pinned = {
        "name": sources.JAVA_ZIP_NAME,
        "url": sources.JAVA_ZIP_URL,
        "sha256": sources.JAVA_ZIP_SHA256,
        "size": sources.JAVA_ZIP_SIZE,
    }
    try:
        r = net.SESSION.head(pinned["url"], allow_redirects=True, timeout=(8, 20))
        if r.status_code == 200:
            return pinned
    except Exception:  # noqa: BLE001
        pass
    try:
        r = requests.get(sources.ADOPTIUM_API_URL, headers={"User-Agent": net.USER_AGENT}, timeout=(10, 25))
        r.raise_for_status()
        data = r.json()
        pkg = data[0]["binary"]["package"]
        return {"name": pkg["name"], "url": pkg["link"], "sha256": pkg["checksum"], "size": pkg["size"]}
    except Exception:  # noqa: BLE001
        return pinned


def _install_java(install_dir: Path, emit: Emit, cancel: threading.Event) -> str:
    """Réutilise Java 17 s'il est déjà configuré ou installé sur le PC ; sinon installe le JRE portable."""
    java_dest = paths.java_dir(install_dir)
    javaw = java_dest / "bin" / "javaw.exe"

    # 1) Java déjà choisi lors d'une installation/mise à jour précédente (portable ou système)
    prev = paths.load_java_selection(install_dir)
    prev_exe = Path(prev.get("java_exe", "")) if prev.get("java_exe") else None
    if prev_exe and prev_exe.is_file():
        prev_home = prev.get("home") or str(prev_exe.parent.parent)
        info = java_detect.probe_java_home(prev_home, prev.get("source", "system"))
        if info:
            info["java_exe"] = prev_exe.as_posix()
            paths.save_java_selection(install_dir, info)
            msg = f"Java {info['version']} déjà installé (conservé)"
            emit(_progress(0, 1.0, msg, "Java 17"))
            return msg

    # 2) Java portable local d'une version précédente (sans fichier cache/java.json)
    if javaw.is_file():
        info = java_detect.probe_java_home(java_dest, "portable")
        if info:
            paths.save_java_selection(install_dir, info)
            msg = f"Java {info['version']} portable déjà installé (conservé)"
            emit(_progress(0, 1.0, msg, "Java 17"))
            return msg

    # 3) Java 17 déjà présent sur le PC (JAVA_HOME, PATH, Oracle/Adoptium/Microsoft/Zulu/Corretto…)
    emit(_progress(0, 0.03, "Recherche de Java 17 déjà installé sur le PC…", "Java 17"))
    found = java_detect.find_java17()
    if found:
        paths.save_java_selection(install_dir, found)
        msg = f"Java {found['version']} détecté sur le PC (réutilisé, aucun téléchargement)"
        emit(_progress(0, 1.0, msg, "Java 17"))
        return f"Java {found['version']} détecté sur le PC (réutilisé)"

    # 4) Aucun Java 17 trouvé : téléchargement du JRE Temurin 17 portable
    emit(_progress(0, 0.06, "Java 17 introuvable sur le PC — téléchargement du JRE portable…", "Téléchargement de Java 17"))
    asset = _resolve_java_asset()
    dl_dir = install_dir / "cache" / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    archive = dl_dir / asset["name"]

    def dl_prog(done: int, total: int):
        tot = total or asset["size"]
        frac = 0.06 + 0.72 * (done / tot if tot else 0)
        emit(_progress(0, frac, f"Téléchargement de Java 17 — {done/1048576:.0f} / {tot/1048576:.0f} Mo", "Téléchargement de Java 17"))

    net.download_file(
        asset["url"], archive, expected_sha256=asset["sha256"], expected_size=asset["size"],
        progress_cb=dl_prog, cancel_event=cancel, timeout=(15, 300),
    )
    emit(_progress(0, 0.8, "Décompression de Java 17…", "Installation de Java 17"))
    tmp = install_dir / "Java.tmp"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)

    def ex_prog(frac: float):
        emit(_progress(0, 0.8 + 0.2 * frac, "Décompression de Java 17…", "Installation de Java 17"))

    _safe_extract_zip(archive, tmp, strip_first=True, progress=ex_prog, cancel_event=cancel)
    if not (tmp / "bin" / "javaw.exe").is_file():
        # certains zips ont une arborescence différente : on cherche javaw.exe
        found_exe = next(tmp.rglob("javaw.exe"), None)
        if not found_exe:
            raise RuntimeError("L'archive Java téléchargée ne contient pas bin/javaw.exe.")
        root = found_exe.parent.parent
        if root != tmp:
            tmp2 = install_dir / "Java.tmp2"
            if tmp2.exists():
                shutil.rmtree(tmp2, ignore_errors=True)
            shutil.move(str(root), str(tmp2))
            shutil.rmtree(tmp, ignore_errors=True)
            tmp = tmp2
    if java_dest.exists():
        shutil.rmtree(java_dest, ignore_errors=True)
    os.replace(tmp, java_dest)
    # Nettoie l'archive pour économiser ~42 Mo
    try:
        archive.unlink(missing_ok=True)
    except OSError:
        pass
    info = java_detect.probe_java_home(java_dest, "downloaded")
    if not info:
        info = {"java_exe": javaw.as_posix(), "home": java_dest.as_posix(), "version": "17.0.21.1", "major": 17, "source": "downloaded"}
    paths.save_java_selection(install_dir, info)
    return "Java 17 installé (portable)"


def _install_freesm(install_dir: Path, emit: Emit, cancel: threading.Event) -> str:
    launcher = paths.launcher_dir(install_dir)
    exe = paths.launcher_exe(install_dir)
    marker = launcher / ".bd_launcher_version"
    # Ne réinstalle pas Freesm s'il est déjà présent (même version ou version inconnue mais valide).
    if exe.is_file() and exe.stat().st_size > 1_000_000:
        try:
            installed_ver = marker.read_text(encoding="utf-8").strip()
        except OSError:
            installed_ver = None
        if installed_ver in (None, "", sources.FREESM_VERSION):
            try:
                if installed_ver != sources.FREESM_VERSION:
                    marker.write_text(sources.FREESM_VERSION, encoding="utf-8")
            except OSError:
                pass
            msg = "Freesm Launcher déjà installé (conservé)"
            emit(_progress(1, 1.0, msg, "Freesm Launcher"))
            return msg

    dl_dir = install_dir / "cache" / "downloads"
    dl_dir.mkdir(parents=True, exist_ok=True)
    archive = dl_dir / "FreesmLauncher-3.0.0-portable.zip"

    def dl_prog(done: int, total: int):
        tot = total or sources.FREESM_ZIP_SIZE
        emit(_progress(1, 0.8 * (done / tot if tot else 0),
                       f"Téléchargement de Freesm Launcher — {done/1048576:.0f} / {tot/1048576:.0f} Mo",
                       "Téléchargement de Freesm Launcher"))

    net.download_file(
        sources.FREESM_ZIP_URL, archive, expected_sha256=sources.FREESM_ZIP_SHA256,
        expected_size=sources.FREESM_ZIP_SIZE, progress_cb=dl_prog, cancel_event=cancel, timeout=(15, 300),
    )
    emit(_progress(1, 0.85, "Installation de Freesm Launcher…", "Installation de Freesm Launcher"))
    launcher.mkdir(parents=True, exist_ok=True)
    _safe_extract_zip(archive, launcher, strip_first=False, cancel_event=cancel)
    if not exe.is_file():
        raise RuntimeError("Freesm Launcher n'a pas pu être installé (freesmlauncher.exe introuvable).")
    try:
        marker.write_text(sources.FREESM_VERSION, encoding="utf-8")
    except OSError:
        pass
    try:
        archive.unlink(missing_ok=True)
    except OSError:
        pass
    return "Freesm Launcher 3.0.0 prêt"


def _copy_installed_exe(install_dir: Path) -> None:
    if os.environ.get("BEYOND_DEPTH_SKIP_EXE_COPY") == "1":
        return
    if not getattr(sys, "frozen", False):
        return
    src = Path(sys.executable).resolve()
    dst = paths.installed_exe(install_dir).resolve()
    if src == dst:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new")
    shutil.copy2(src, tmp)
    try:
        os.replace(tmp, dst)
    except PermissionError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError(
            "Impossible de mettre à jour BeyondDepth.exe : ferme le jeu et Freesm Launcher puis réessaie."
        ) from e


def run_install(install_dir: Path, username: str, emit: Emit, cancel: threading.Event | None = None) -> dict:
    """Exécute l'installation complète. Les événements sont envoyés via emit()."""
    cancel = cancel or threading.Event()
    install_dir = Path(install_dir)
    was_installed = bool(paths.launcher_exe(install_dir).is_file() and paths.load_config(install_dir).get("username"))
    try:
        install_dir.mkdir(parents=True, exist_ok=True)
        (install_dir / "cache" / "downloads").mkdir(parents=True, exist_ok=True)

        # Étape 0 : Java (réutilisé s'il est déjà installé sur le PC)
        emit(_step_event(0, "running", "Recherche de Java 17 déjà installé sur le PC…"))
        emit(_progress(0, 0.01, "Vérification de Java 17 sur le PC…", "Java 17"))
        java_detail = _install_java(install_dir, emit, cancel)
        emit(_step_event(0, "done", java_detail))
        emit(_progress(0, 1.0, java_detail, "Java 17"))
        if cancel.is_set():
            raise net.CancelledError()

        # Étape 1 : Freesm
        emit(_step_event(1, "running", "Téléchargement de Freesm Launcher…"))
        emit(_progress(1, 0.01, "Préparation de Freesm Launcher…", "Freesm Launcher"))
        freesm_detail = _install_freesm(install_dir, emit, cancel)
        emit(_step_event(1, "done", freesm_detail))
        emit(_progress(1, 1.0, freesm_detail, "Freesm Launcher"))
        if cancel.is_set():
            raise net.CancelledError()

        # Étape 2 : Pack
        emit(_step_event(2, "running", "Vérification et téléchargement des mods…"))
        updater = PackUpdater(install_dir)
        last = {"title": "", "text": "", "t": 0.0}

        def pack_cb(frac: float, title: str, detail: str):
            # limitation du débit d'événements pour ne pas saturer l'interface
            now = time.time()
            if title == last["title"] and detail == last["text"]:
                return
            if now - last["t"] < 0.04 and frac < 0.999:
                return
            last.update(title=title, text=detail, t=now)
            emit(_progress(2, frac, detail, title))
            if title:
                emit(_step_event(2, "running", title))

        summary = updater.sync(progress_cb=pack_cb, cancel_event=cancel)
        pack_detail = f"{summary['total_files']} fichiers vérifiés"
        if summary["downloaded"]:
            pack_detail += f" • {summary['downloaded']} téléchargé(s)"
        if summary["offline"]:
            pack_detail += " • hors-ligne"
        emit(_step_event(2, "done", pack_detail))
        emit(_progress(2, 1.0, pack_detail, "Pack Beyond Depth"))
        if cancel.is_set():
            raise net.CancelledError()

        # Étape 3 : Configuration (fusion, sans écraser compte ni réglages existants)
        emit(_step_event(3, "running", "Mise à jour de la configuration (sans réinstallation)…" if was_installed
                         else "Configuration du launcher et du compte…"))
        emit(_progress(3, 0.2, "Mise à jour de l'application…" if was_installed else "Copie de l'application…", "Configuration"))
        _copy_installed_exe(install_dir)
        emit(_progress(3, 0.55, "Fusion des réglages Freesm (compte et options conservés)…" if was_installed
                       else "Écriture des configurations Freesm…", "Configuration"))
        cfg = freesm_setup.configure_all(install_dir, username)
        if cancel.is_set():
            raise net.CancelledError()
        detail_done = "Compte et réglages conservés — aucune réinstallation" if was_installed else "Compte hors-ligne, instance et raccourcis prêts"
        emit(_step_event(3, "done", detail_done))
        emit(_progress(3, 1.0, "Mise à jour terminée (sans réinstallation)" if was_installed else "Installation terminée", "Configuration"))
        result = {
            "username": username,
            "install_dir": str(install_dir),
            "shortcuts": cfg["shortcuts"],
            "pack_version": summary["pack_version"],
            "offline": summary["offline"],
            "downloaded": summary["downloaded"],
            "removed": summary["removed"],
            "bundle_updated": summary["bundle_updated"],
            "total_files": summary["total_files"],
            "updated": was_installed,
        }
        emit({"type": "done", "summary": result})
        return result
    except net.CancelledError:
        emit({"type": "cancelled"})
        raise
    except Exception as e:  # noqa: BLE001
        emit({"type": "error", "message": str(e), "detail": f"{type(e).__name__}: {e}"})
        raise
