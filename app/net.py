"""Téléchargements HTTP, vérification SHA-256 et manifeste du pack."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Callable

import requests

from . import sources

USER_AGENT = f"BeyondDepthSetup/{sources.APP_VERSION} (+https://github.com/{sources.GITHUB_SLUG})"
CHUNK = 256 * 1024
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": USER_AGENT})


class NetworkError(Exception):
    pass


class DownloadError(Exception):
    pass


class CancelledError(Exception):
    pass


def sha256_file(path: str | os.PathLike, cancel_event: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise CancelledError()
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def is_valid_file(path: str | os.PathLike, size: int | None, sha256: str | None) -> bool:
    try:
        p = Path(path)
        if not p.is_file():
            return False
        if size is not None and p.stat().st_size != size:
            return False
        if sha256 and sha256_file(p).lower() != sha256.lower():
            return False
        return True
    except OSError:
        return False


def fetch_manifest(manifest_url: str, cache_path: Path | None = None) -> tuple[dict, bool]:
    """Récupère pack/manifest.json. Retourne (manifest, offline).

    En cas d'échec réseau, utilise le dernier manifeste mis en cache s'il existe.
    Pour le dépôt officiel, l'API GitHub est essayée d'abord (pas de cache CDN de 5 min),
    puis raw.githubusercontent.com en secours.
    """
    is_official = manifest_url.rstrip("/") == sources.MANIFEST_URL.rstrip("/")
    headers = {
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Accept": "application/vnd.github.raw+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    last_err: Exception | None = None
    for attempt in range(3):
        cb = int(time.time() * 1000) + attempt
        candidates = ([f"{sources.MANIFEST_API_URL}&cb={cb}", f"{manifest_url}?cb={cb}"] if is_official
                      else [f"{manifest_url}{'&' if '?' in manifest_url else '?'}cb={cb}"])
        for url in candidates:
            try:
                r = SESSION.get(url, headers=headers, timeout=(10, 30))
                if r.status_code == 200:
                    data = r.json()
                    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
                        raise NetworkError("Format de manifeste invalide")
                    if cache_path is not None:
                        try:
                            cache_path.parent.mkdir(parents=True, exist_ok=True)
                            tmp = cache_path.with_suffix(".tmp")
                            tmp.write_bytes(r.content)
                            os.replace(tmp, cache_path)
                        except OSError:
                            pass
                    return data, False
                last_err = NetworkError(f"GitHub a répondu HTTP {r.status_code}")
            except Exception as e:  # noqa: BLE001
                last_err = e
        time.sleep(1.2 * (attempt + 1))
    if cache_path is not None and cache_path.is_file():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("files"), list):
                return data, True
        except Exception:  # noqa: BLE001
            pass
    raise NetworkError(
        "Impossible de récupérer la liste des mods sur GitHub. "
        "Vérifie la connexion Internet puis réessaie."
    ) from last_err


def download_file(
    url: str,
    dest: str | os.PathLike,
    *,
    expected_sha256: str | None = None,
    expected_size: int | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
    cancel_event: threading.Event | None = None,
    retries: int = 4,
    timeout: tuple[float, float] = (15, 180),
    fallback_urls: list[str] | None = None,
) -> int:
    """Télécharge un fichier avec reprise/retry, vérifie taille + SHA-256, puis remplace atomiquement."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if expected_size and dest.is_file() and dest.stat().st_size == expected_size and (not expected_sha256 or is_valid_file(dest, expected_size, expected_sha256)):
        if progress_cb:
            progress_cb(expected_size, expected_size)
        return expected_size

    urls = [url] + [u for u in (fallback_urls or []) if u and u != url]
    part = dest.with_name(dest.name + ".part")
    last_err: Exception | None = None
    for attempt in range(retries):
        for current_url in urls:
            try:
                if cancel_event is not None and cancel_event.is_set():
                    raise CancelledError()
                with SESSION.get(current_url, stream=True, timeout=timeout, allow_redirects=True) as r:
                    if r.status_code != 200:
                        raise DownloadError(f"HTTP {r.status_code}")
                    header_size = r.headers.get("Content-Length")
                    total = int(header_size) if header_size and header_size.isdigit() else (expected_size or 0)
                    done = 0
                    if progress_cb:
                        progress_cb(0, total)
                    with open(part, "wb") as f:
                        for chunk in r.iter_content(CHUNK):
                            if cancel_event is not None and cancel_event.is_set():
                                raise CancelledError()
                            if not chunk:
                                continue
                            f.write(chunk)
                            done += len(chunk)
                            if progress_cb:
                                progress_cb(done, total)
                if expected_size and done != expected_size:
                    raise DownloadError(f"Taille incorrecte ({done} au lieu de {expected_size})")
                if total and done != total:
                    raise DownloadError(f"Téléchargement incomplet ({done}/{total} octets)")
                if expected_sha256:
                    got = sha256_file(part)
                    if got.lower() != expected_sha256.lower():
                        raise DownloadError("SHA-256 incorrect")
                os.replace(part, dest)
                return done
            except CancelledError:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            except Exception as e:  # noqa: BLE001
                last_err = e
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
                if cancel_event is not None and cancel_event.is_set():
                    raise CancelledError() from e
                time.sleep(1.2 * (attempt + 1))
    raise DownloadError(f"Téléchargement impossible : {last_err}")
