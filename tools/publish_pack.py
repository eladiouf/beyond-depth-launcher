#!/usr/bin/env python3
"""Publie le pack Beyond Depth sur GitHub Releases et génère pack/manifest.json.

Usage :
    python tools/publish_pack.py --source-instance <chemin> --overrides <dossier> --jobs <jobs.json>
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

DEFAULT_REPO = "eladiouf/beyond-depth-launcher"
DEFAULT_RELEASE = "pack-v1"
MANIFEST_URL_TEMPLATE = "https://github.com/{repo}/releases/download/{tag}/{asset}"


def log(*a):
    print(*a, flush=True)


def find_token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    try:
        p = subprocess.run(
            [r"C:\Program Files\Git\bin\bash.exe", "-lc", "printf 'protocol=https\\nhost=github.com\\n\\n' | git credential fill"],
            capture_output=True, text=True, timeout=30,
        )
        cred = dict(line.split("=", 1) for line in p.stdout.splitlines() if "=" in line)
        if cred.get("password"):
            return cred["password"].strip()
    except Exception as e:  # noqa: BLE001
        log("Impossible de lire le credential Git:", e)
    raise SystemExit("Token GitHub introuvable. Définis GITHUB_TOKEN.")


def sha256_file(path: str | os.PathLike, bufsize: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(bufsize)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def safe_asset_name(index: int, filename: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._-")
    stem, ext = os.path.splitext(safe)
    if len(safe) > 80:
        stem = stem[: max(1, 80 - len(ext))]
        safe = stem + ext
    return f"bd_{index:04d}_{safe}"


class GitHub:
    def __init__(self, token: str, repo: str):
        self.repo = repo
        self.s = requests.Session()
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "beyond-depth-publisher",
        })

    def request(self, method: str, url: str, *, retries: int = 5, **kw):
        last = None
        for attempt in range(retries):
            try:
                r = self.s.request(method, url, timeout=kw.pop("timeout", (20, 180)), **kw)
                if r.status_code in (403, 429) and attempt < retries - 1:
                    wait = int(r.headers.get("Retry-After") or (5 * (attempt + 1)))
                    log(f"  rate-limit {r.status_code}, attente {wait}s...")
                    time.sleep(min(wait, 60))
                    continue
                if r.status_code >= 500 and attempt < retries - 1:
                    time.sleep(2 * (attempt + 1))
                    continue
                return r
            except requests.RequestException as e:
                last = e
                time.sleep(2 * (attempt + 1))
        if last:
            raise last
        return r

    def api(self, method: str, path: str, **kw):
        return self.request(method, f"https://api.github.com{path}", **kw)

    def ensure_release(self, tag: str, name: str, body: str) -> dict:
        r = self.api("GET", f"/repos/{self.repo}/releases/tags/{quote(tag)}")
        if r.status_code == 200:
            return r.json()
        if r.status_code != 404:
            raise RuntimeError(f"GET release {tag}: {r.status_code} {r.text[:300]}")
        r = self.api("POST", f"/repos/{self.repo}/releases", json={
            "tag_name": tag,
            "target_commitish": "main",
            "name": name,
            "body": body,
            "draft": False,
            "prerelease": False,
        })
        if r.status_code not in (200, 201):
            raise RuntimeError(f"POST release {tag}: {r.status_code} {r.text[:500]}")
        return r.json()

    def list_assets(self, release_id: int) -> dict[str, dict]:
        assets: dict[str, dict] = {}
        page = 1
        while True:
            r = self.api("GET", f"/repos/{self.repo}/releases/{release_id}/assets?per_page=100&page={page}")
            if r.status_code != 200:
                raise RuntimeError(f"list assets: {r.status_code} {r.text[:300]}")
            batch = r.json()
            if not batch:
                break
            for a in batch:
                assets[a["name"]] = a
            if len(batch) < 100:
                break
            page += 1
        return assets

    def delete_asset(self, asset_id: int):
        r = self.api("DELETE", f"/repos/{self.repo}/releases/assets/{asset_id}")
        if r.status_code not in (204, 404):
            raise RuntimeError(f"delete asset {asset_id}: {r.status_code} {r.text[:200]}")

    def upload_asset(self, release_id: int, asset_name: str, file_path: str, label: str | None = None) -> dict:
        # Upload host is uploads.github.com, not api.github.com
        q = f"name={quote(asset_name)}"
        if label:
            q += f"&label={quote(label)}"
        url = f"https://uploads.github.com/repos/{self.repo}/releases/{release_id}/assets?{q}"
        last = None
        for attempt in range(5):
            try:
                with open(file_path, "rb") as fh:
                    r = self.s.post(url, data=fh, headers={"Content-Type": "application/octet-stream"}, timeout=(30, 600))
                if r.status_code in (200, 201):
                    return r.json()
                if r.status_code == 422 and "already_exists" in r.text:
                    raise FileExistsError(asset_name)
                last = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code in (403, 429):
                    time.sleep(int(r.headers.get("Retry-After") or 10 * (attempt + 1)))
                elif r.status_code >= 500:
                    time.sleep(3 * (attempt + 1))
                else:
                    break
            except requests.RequestException as e:
                last = repr(e)
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"upload {asset_name} échoué: {last}")


def build_overrides_zip(overrides_dir: Path, out_zip: Path) -> tuple[str, int, int]:
    include = ["config", "defaultconfigs", "essential", "kubejs", "resourcepacks", "shaderpacks"]
    count = 0
    t0 = time.time()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for top in include:
            base = overrides_dir / top
            if not base.exists():
                continue
            for root, dirs, files in os.walk(base):
                dirs.sort()
                files.sort()
                for fn in files:
                    full = Path(root) / fn
                    arc = full.relative_to(overrides_dir).as_posix()
                    zf.write(full, arc)
                    count += 1
    size = out_zip.stat().st_size
    sha = sha256_file(out_zip)
    log(f"overrides.zip: {count} fichiers, {size/1048576:.1f} MB, sha256={sha[:12]} ({time.time()-t0:.1f}s)")
    return sha, size, count


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--release", default=DEFAULT_RELEASE)
    ap.add_argument("--source-instance", required=True, help="Instance Freesm Beyond-Depth (contient minecraft/)")
    ap.add_argument("--overrides", required=True, help="Dossier overrides extrait du zip du pack")
    ap.add_argument("--jobs", required=True, help="JSON des 528 fichiers (rel, dest, sha1, size)")
    ap.add_argument("--project-dir", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--skip-upload", action="store_true")
    args = ap.parse_args()

    repo = args.repo
    tag = args.release
    project = Path(args.project_dir)
    source_mc = Path(args.source_instance) / "minecraft"
    jobs = json.loads(Path(args.jobs).read_text(encoding="utf-8"))
    overrides_dir = Path(args.overrides)
    build_dir = project / "build"
    build_dir.mkdir(exist_ok=True)
    state_path = build_dir / "publish_state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"uploaded": {}}

    gh = GitHub(find_token(), repo)
    log(f"Dépôt: {repo} | Release: {tag} | {len(jobs)} fichiers de base")

    # 1) overrides.zip
    ov_tmp = build_dir / "overrides_build.zip"
    ov_sha, ov_size, ov_count = build_overrides_zip(overrides_dir, ov_tmp)
    ov_asset = f"bd_overrides_{ov_sha[:12]}.zip"
    (build_dir / ov_asset).write_bytes(ov_tmp.read_bytes()) if not (build_dir / ov_asset).exists() else None
    ov_zip_path = build_dir / ov_asset

    # 2) manifeste des fichiers de base
    entries = []
    for idx, j in enumerate(sorted(jobs, key=lambda x: x["rel"].replace("\\", "/")), start=1):
        src = Path(j["dest"])
        if not src.is_file():
            raise SystemExit(f"Fichier manquant: {src}")
        rel = j["rel"].replace("\\", "/")
        sha = sha256_file(src)
        size = src.stat().st_size
        asset = safe_asset_name(idx, src.name)
        entries.append({
            "path": rel,
            "size": size,
            "sha256": sha,
            "source": str(src),
            "asset": asset,
            "url": MANIFEST_URL_TEMPLATE.format(repo=repo, tag=tag, asset=quote(asset)),
        })

    # 3) release
    if args.skip_upload:
        release_id = 0
    else:
        rel_obj = gh.ensure_release(
            tag,
            "Beyond Depth — Pack v13.0.9 (ressources)",
            "Ressources du modpack Beyond Depth (Forge 47.4.29 / Minecraft 1.20.1) utilisées par l'installateur et l'updater.\n\n"
            "Chaque fichier est vérifié par SHA-256 via `pack/manifest.json`.",
        )
        release_id = rel_obj["id"]
        existing = gh.list_assets(release_id)
        log(f"Release id={release_id}, assets déjà présents: {len(existing)}")

        upload_tasks = [(ov_asset, str(ov_zip_path), "overrides du pack")]
        upload_tasks += [(e["asset"], e["source"], e["path"]) for e in entries]
        total = len(upload_tasks)
        total_bytes = sum(os.path.getsize(p) for _, p, _ in upload_tasks)
        lock = threading.Lock()
        done = {"n": 0, "bytes": 0, "uploaded": 0, "skipped": 0, "errors": []}
        t0 = time.time()

        def upload_one(task):
            asset_name, path, label = task
            try:
                sha = sha256_file(path)
                ex = existing.get(asset_name)
                if ex is not None:
                    digest = ex.get("digest") or ""
                    if ex.get("size") == os.path.getsize(path) and (digest == f"sha256:{sha}" or digest == ""):
                        with lock:
                            done["n"] += 1
                            done["bytes"] += os.path.getsize(path)
                            done["skipped"] += 1
                        return
                    gh.delete_asset(ex["id"])
                gh.upload_asset(release_id, asset_name, path, label=label)
                with lock:
                    done["n"] += 1
                    done["bytes"] += os.path.getsize(path)
                    done["uploaded"] += 1
                state["uploaded"][asset_name] = {"sha256": sha, "size": os.path.getsize(path)}
            except Exception as e:  # noqa: BLE001
                with lock:
                    done["n"] += 1
                    done["errors"].append((asset_name, repr(e)))
                log(f"ERREUR {asset_name}: {e}")

        log(f"Upload de {total} assets ({total_bytes/1048576:.1f} MB) avec {args.workers} workers...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = []
            for task in upload_tasks:
                futs.append(pool.submit(upload_one, task))
            last_print = 0.0
            for f in concurrent.futures.as_completed(futs):
                f.result()
                now = time.time()
                if now - last_print >= 5 or done["n"] == total:
                    last_print = now
                    el = max(now - t0, 0.1)
                    mb = done["bytes"] / 1048576
                    log(f"  [{done['n']:3d}/{total}] {mb:7.1f} MB | {mb/el:5.1f} MB/s | up={done['uploaded']} skip={done['skipped']} err={len(done['errors'])}")
                    state_path.write_text(json.dumps(state, indent=1), encoding="utf-8")
        if done["errors"]:
            log("ERREURS:", done["errors"][:10])
            raise SystemExit(1)
        log(f"Upload terminé en {time.time()-t0:.0f}s.")

    manifest = {
        "schema": 1,
        "name": "Beyond Depth",
        "pack_version": "13.0.9",
        "minecraft": "1.20.1",
        "loader": "forge-47.4.29",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repo": repo,
        "release": tag,
        "bundle": {
            "path": "overrides",
            "asset": ov_asset,
            "size": ov_size,
            "sha256": ov_sha,
            "files": ov_count,
            "url": MANIFEST_URL_TEMPLATE.format(repo=repo, tag=tag, asset=quote(ov_asset)),
        },
        "files": [{k: v for k, v in e.items() if k != "source"} for e in entries],
    }
    out = project / "pack" / "manifest.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"Manifeste écrit: {out} ({out.stat().st_size/1024:.1f} Ko, {len(entries)} fichiers)")


if __name__ == "__main__":
    main()
