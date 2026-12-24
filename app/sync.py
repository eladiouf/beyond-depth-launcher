"""Synchronisation du pack Beyond Depth depuis GitHub Releases."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

from . import freesm_setup, net, paths, servers, sources

ProgressCB = Callable[[float, str, str], None]


def manifest_fingerprint(manifest: dict) -> str:
    """Empreinte stable du contenu du pack (fichiers + bundle), pour détecter une mise à jour."""
    files = manifest.get("files") or []
    sig_files = sorted(
        [[e.get("path"), e.get("size"), (e.get("sha256") or "").lower()] for e in files],
        key=lambda x: x[0] or "",
    )
    bundle = manifest.get("bundle") or {}
    sig = {"files": sig_files, "bundle": {"sha256": bundle.get("sha256"), "size": bundle.get("size")}}
    raw = json.dumps(sig, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def check_update_status(install_dir: Path, manifest_url: str | None = None) -> dict:
    """Vérifie rapidement si le manifeste distant diffère de la dernière synchro locale.

    Ne télécharge aucun fichier du pack et ne modifie pas le cache.
    """
    install_dir = Path(install_dir)
    try:
        manifest, offline = net.fetch_manifest(manifest_url or sources.MANIFEST_URL, None)
    except Exception as e:  # noqa: BLE001
        return {"available": None, "error": str(e)}
    remote_fp = manifest_fingerprint(manifest)
    state = load_state(install_dir)
    local_fp = state.get("manifest_fingerprint")
    if not local_fp:
        cache = install_dir / "cache" / "manifest.json"
        if cache.is_file():
            try:
                local_fp = manifest_fingerprint(json.loads(cache.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                local_fp = None
    remote_mods = {PurePosixPath(e["path"]).name for e in (manifest.get("files") or []) if str(e.get("path", "")).startswith("mods/")}
    mods_dir = paths.game_dir(install_dir) / "mods"
    local_mods = {p.name for p in mods_dir.iterdir() if p.is_file()} if mods_dir.is_dir() else set()
    return {
        "available": (local_fp != remote_fp),
        "known": bool(local_fp),
        "offline": offline,
        "pack_version": manifest.get("pack_version", sources.PACK_VERSION),
        "file_count": len(manifest.get("files") or []),
        "new_mods": len(remote_mods - local_mods),
        "removed_mods": len(local_mods - remote_mods),
    }


def _safe_rel(rel: str, allowed_top: tuple[str, ...]) -> PurePosixPath:
    rel = rel.replace("\\", "/")
    p = PurePosixPath(rel)
    if p.is_absolute() or any(part in ("", ".", "..") for part in p.parts) or ":" in rel:
        raise ValueError(f"Chemin de fichier invalide: {rel!r}")
    if len(p.parts) < 2 or p.parts[0] not in allowed_top:
        raise ValueError(f"Dossier de destination interdit: {rel!r}")
    return p


def _state_path(install_dir: Path) -> Path:
    return install_dir / "sync_state.json"


def load_state(install_dir: Path) -> dict:
    try:
        return json.loads(_state_path(install_dir).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_state(install_dir: Path, state: dict) -> None:
    install_dir.mkdir(parents=True, exist_ok=True)
    p = _state_path(install_dir)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _print(*a):
    try:
        print(*a, flush=True)
    except Exception:  # noqa: BLE001
        pass


class PackUpdater:
    def __init__(self, install_dir: Path, manifest_url: str | None = None, max_workers: int = 6):
        self.install_dir = Path(install_dir)
        self.manifest_url = manifest_url or sources.MANIFEST_URL
        self.max_workers = max_workers
        self.game_dir = paths.game_dir(self.install_dir)
        self.cache_dir = self.install_dir / "cache"
        self.manifest_cache = self.cache_dir / "manifest.json"
        self.downloads_dir = self.cache_dir / "downloads"

    def _extract_overrides(self, zip_path: Path, progress: Callable[[float], None] | None = None,
                           cancel_event: threading.Event | None = None) -> int:
        game_dir = self.game_dir.resolve()
        game_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            total = max(1, len(infos))
            for info in infos:
                if cancel_event is not None and cancel_event.is_set():
                    raise net.CancelledError()
                rel = _safe_rel(info.filename, ("config", "defaultconfigs", "essential", "kubejs", "resourcepacks", "shaderpacks"))
                target = (game_dir / Path(*rel.parts)).resolve()
                if not str(target).lower().startswith(str(game_dir).lower() + os.sep):
                    raise ValueError(f"Chemin zip interdit: {info.filename!r}")
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                count += 1
                if progress and (count % 150 == 0 or count == total):
                    progress(count / total)
        return count

    def sync(self, progress_cb: ProgressCB | None = None, cancel_event: threading.Event | None = None) -> dict:
        cb = progress_cb or (lambda f, t, d: None)
        cancel = cancel_event or threading.Event()

        def check_cancel():
            if cancel.is_set():
                raise net.CancelledError()

        def say(f: float, title: str, detail: str = ""):
            _print(f"[sync {f*100:5.1f}%] {title} — {detail}")
            cb(max(0.0, min(1.0, f)), title, detail)

        self.game_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # 1) Manifeste
        say(0.005, "Connexion à GitHub…", "Recherche de la dernière version du pack")
        manifest, offline = net.fetch_manifest(self.manifest_url, self.manifest_cache)
        files = manifest.get("files") or []
        bundle = manifest.get("bundle")
        if not files:
            raise net.NetworkError("Le manifeste du pack est vide ou invalide.")
        fingerprint = manifest_fingerprint(manifest)
        total_files = len(files)
        state = load_state(self.install_dir)
        bytes_downloaded = 0
        offline_note = "Mode hors-ligne : dernier manifeste en cache" if offline else ""

        # 2) Bundle overrides (configs, kubejs, resourcepacks/shaderpacks du pack)
        bundle_updated = False
        bundle_sha = (bundle or {}).get("sha256")
        bundle_ok = bool(
            bundle and bundle_sha
            and state.get("bundle_sha256") == bundle_sha
            and (self.game_dir / "config").is_dir()
            and (self.game_dir / "kubejs").is_dir()
            and (self.game_dir / "defaultconfigs").is_dir()
        )
        if bundle and not bundle_ok:
            asset_name = bundle.get("asset") or f"overrides_{bundle_sha[:12]}.zip"
            bundle_zip = self.downloads_dir / asset_name
            b_total = bundle.get("size") or 0
            say(0.03, "Téléchargement des configurations…", offline_note or "Préparation du pack de configs")

            def bprog(done: int, total: int):
                tot = total or b_total
                frac = 0.03 + 0.12 * (done / tot if tot else 0)
                say(frac, "Téléchargement des configurations…",
                    f"{done/1048576:.1f} / {tot/1048576:.1f} Mo")

            net.download_file(
                bundle["url"], bundle_zip, expected_sha256=bundle.get("sha256"),
                expected_size=bundle.get("size"), progress_cb=bprog, cancel_event=cancel, timeout=(15, 300),
            )
            bytes_downloaded += b_total

            def eprog(frac: float):
                say(0.15 + 0.07 * frac, "Installation des configurations…", "Extraction des fichiers du pack")

            say(0.15, "Installation des configurations…", "Extraction des fichiers du pack")
            count = self._extract_overrides(bundle_zip, progress=eprog, cancel_event=cancel)
            state["bundle_sha256"] = bundle_sha
            state["bundle_extracted"] = True
            state["bundle_files"] = count
            _save_state(self.install_dir, state)
            bundle_updated = True
            verify_start, verify_end = 0.22, 0.42
        else:
            say(0.03, "Configurations à jour", offline_note or "Aucune mise à jour des configs")
            verify_start, verify_end = 0.03, 0.30
        check_cancel()

        # 3) Vérification des 528 fichiers de base (hash SHA-256)
        entries: list[tuple[dict, Path]] = []
        for e in files:
            rel = _safe_rel(e["path"], ("mods", "resourcepacks", "shaderpacks"))
            entries.append((e, self.game_dir / Path(*rel.parts)))

        def check_one(item):
            e, local = item
            if cancel.is_set():
                raise net.CancelledError()
            try:
                if not local.is_file() or local.stat().st_size != e.get("size"):
                    return e, local, False
                return e, local, net.sha256_file(local, cancel).lower() == e["sha256"].lower()
            except OSError:
                return e, local, False

        say(verify_start, "Vérification des mods…", f"0 / {total_files} fichiers vérifiés")
        missing: list[tuple[dict, Path]] = []
        verified = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futs = [pool.submit(check_one, it) for it in entries]
            for fut in concurrent.futures.as_completed(futs):
                e, local, ok = fut.result()
                verified += 1
                if not ok:
                    missing.append((e, local))
                if verified % 8 == 0 or verified == total_files:
                    frac = verify_start + (verify_end - verify_start) * (verified / total_files)
                    say(frac, "Vérification des mods…", f"{verified} / {total_files} fichiers vérifiés")
        check_cancel()

        # 4) Téléchargement des fichiers manquants / modifiés
        downloaded = 0
        if missing:
            if offline:
                raise net.DownloadError(
                    f"Connexion à GitHub indisponible : {len(missing)} fichier(s) du pack manquent ou sont modifiés."
                )
            missing_bytes = sum(e.get("size", 0) for e, _ in missing)
            dl_start, dl_end = verify_end, 0.985
            lock = threading.Lock()
            counters = {"done_files": 0, "done_bytes": 0}
            total_missing = len(missing)
            total_mb = missing_bytes / 1048576

            def emit_dl():
                frac = dl_start + (dl_end - dl_start) * (counters["done_bytes"] / missing_bytes if missing_bytes else 1)
                say(frac, "Téléchargement des mods…",
                    f"{counters['done_files']} / {total_missing} fichiers • "
                    f"{counters['done_bytes']/1048576:.0f} / {total_mb:.0f} Mo")

            emit_dl()

            def dl_worker(item):
                e, local = item
                size = e.get("size", 0)
                prog = {"n": 0}

                def on_prog(done: int, total: int):
                    with lock:
                        new = max(prog["n"], min(done, size))
                        counters["done_bytes"] += new - prog["n"]
                        prog["n"] = new
                        emit_dl()

                try:
                    net.download_file(
                        e["url"], local, expected_sha256=e["sha256"], expected_size=e.get("size"),
                        progress_cb=on_prog, cancel_event=cancel, timeout=(15, 300),
                    )
                except Exception:
                    with lock:
                        counters["done_bytes"] -= prog["n"]
                    raise
                with lock:
                    counters["done_bytes"] += max(0, size - prog["n"])
                    prog["n"] = size
                    counters["done_files"] += 1
                    emit_dl()

            with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futs = [pool.submit(dl_worker, it) for it in missing]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()
            bytes_downloaded += missing_bytes
            downloaded = total_missing
            check_cancel()
        else:
            say(dl_end := 0.985, "Tout est à jour",
                f"{total_files} fichiers vérifiés" + (f" • {offline_note}" if offline else ""))

        # 5) Nettoyage des mods obsolètes (jamais hors-ligne)
        removed = 0
        if not offline:
            expected_mods = {PurePosixPath(e["path"]).name for e in files if e["path"].startswith("mods/")}
            mods_dir = self.game_dir / "mods"
            if mods_dir.is_dir():
                for f in mods_dir.iterdir():
                    if f.is_file() and f.name not in expected_mods:
                        try:
                            f.unlink()
                            removed += 1
                        except OSError:
                            pass

        # 6) Serveurs préchargés (VeryCloud, etc.) — fusionnés dans servers.dat sans écraser l'existant
        servers_added = 0
        try:
            servers_added = servers.ensure_default_servers(self.game_dir)
        except Exception:  # noqa: BLE001
            servers_added = 0

        state.update({
            "pack_version": manifest.get("pack_version", sources.PACK_VERSION),
            "release": manifest.get("release"),
            "file_count": total_files,
            "manifest_fingerprint": fingerprint,
            "last_sync": paths.utc_now(),
            "last_offline": offline,
        })
        _save_state(self.install_dir, state)

        detail = f"{total_files} fichiers vérifiés"
        if downloaded:
            detail += f" • {downloaded} téléchargé(s)"
        if removed:
            detail += f" • {removed} ancien(s) retiré(s)"
        if servers_added:
            detail += " • serveur VeryCloud préchargé"
        if offline_note:
            detail += f" • {offline_note}"
        say(1.0, "Pack à jour", detail)
        return {
            "offline": offline,
            "total_files": total_files,
            "downloaded": downloaded,
            "removed": removed,
            "servers_added": servers_added,
            "bundle_updated": bundle_updated,
            "bytes_downloaded": bytes_downloaded,
            "pack_version": manifest.get("pack_version", sources.PACK_VERSION),
            "fingerprint": fingerprint,
            "manifest": manifest,
        }


def launch_game(install_dir: Path) -> subprocess.Popen:
    """Lance Freesm directement sur l'instance Beyond Depth (sans re-synchroniser)."""
    exe = paths.launcher_exe(install_dir)
    if not exe.is_file():
        raise FileNotFoundError("Freesm Launcher est introuvable. Relance l'installateur pour réparer.")
    # Copie les DLL VCRUNTIME à côté de Freesm : sinon Freesm les charge depuis le dossier
    # temporaire _MEI de BeyondDepth.exe (PyInstaller onefile), qui ne peut alors plus être supprimé.
    freesm_setup.ensure_launcher_runtime(exe.parent)
    env = paths.child_env()
    env["BEYOND_DEPTH_SKIP_SYNC"] = "1"
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    return subprocess.Popen(
        [str(exe), "--launch", sources.INSTANCE_ID],
        cwd=str(exe.parent), env=env, close_fds=True, creationflags=flags,
    )
