#!/usr/bin/env python3
"""Ajoute ou retire des mods du pack et met à jour GitHub + pack/manifest.json.

Exemples :
    python tools/add_mod.py --add "C:\\Downloads\\mon_mod.jar"
    python tools/add_mod.py --add-dir "C:\\Downloads\\nouveaux_mods"
    python tools/add_mod.py --remove mods/ancien_mod.jar
    python tools/add_mod.py --list
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_pack import GitHub, MANIFEST_URL_TEMPLATE, find_token, safe_asset_name, sha256_file  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "pack" / "manifest.json"


def save_manifest(m: dict) -> None:
    m["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    MANIFEST.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def next_index(files: list[dict], used_assets: set[str]) -> int:
    max_idx = 0
    for e in files:
        mm = re.match(r"bd_(\d+)_", e.get("asset", ""))
        if mm:
            max_idx = max(max_idx, int(mm.group(1)))
    for a in used_assets:
        mm = re.match(r"bd_(\d+)_", a)
        if mm:
            max_idx = max(max_idx, int(mm.group(1)))
    return max_idx + 1


def git_commit_push(message: str, push: bool) -> None:
    subprocess.run(["git", "-C", str(ROOT), "add", "pack/manifest.json"], check=True)
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--quiet"])
    if r.returncode == 0:
        print("Aucun changement dans le manifeste.")
        return
    subprocess.run(["git", "-C", str(ROOT), "commit", "-m", message], check=True)
    if push:
        subprocess.run(["git", "-C", str(ROOT), "push"], check=True)
        print("Manifeste poussé sur GitHub : les joueurs recevront la mise à jour au prochain lancement.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--add", action="append", default=[], help="Fichier à ajouter (mods/)")
    ap.add_argument("--add-dir", help="Dossier de fichiers à ajouter (mods/)")
    ap.add_argument("--kind", choices=["mods", "resourcepacks", "shaderpacks"], default="mods")
    ap.add_argument("--remove", action="append", default=[], help="Chemin relatif à retirer, ex: mods/ancien.jar")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--message", default="")
    args = ap.parse_args()

    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files: list[dict] = m["files"]
    if args.list:
        for e in sorted(files, key=lambda x: x["path"]):
            print(f"{e['size']/1048576:7.1f} Mo  {e['path']}")
        print(f"{len(files)} fichiers — pack {m.get('pack_version')} — release {m.get('release')}")
        return

    add_paths: list[Path] = []
    for p in args.add:
        add_paths.append(Path(p))
    if args.add_dir:
        d = Path(args.add_dir)
        if not d.is_dir():
            raise SystemExit(f"Dossier introuvable: {d}")
        add_paths.extend(sorted(p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")))

    remove_paths = [p.replace("\\", "/").lstrip("/") for p in args.remove]
    if not add_paths and not remove_paths:
        ap.error("Rien à faire : utilise --add, --add-dir, --remove ou --list.")

    repo = m["repo"]
    tag = m["release"]
    gh = GitHub(find_token(), repo)
    r = gh.api("GET", f"/repos/{repo}/releases/tags/{quote(tag)}")
    if r.status_code != 200:
        raise SystemExit(f"Release {tag} introuvable: {r.status_code} {r.text[:200]}")
    rel = r.json()
    release_id = rel["id"]
    existing = gh.list_assets(release_id)
    used_assets = set(existing.keys())
    files_by_path = {e["path"]: e for e in files}
    changes = []

    # 1) Ajouts / remplacements
    idx = next_index(files, used_assets)
    for src in add_paths:
        if not src.is_file():
            raise SystemExit(f"Fichier introuvable: {src}")
        name = src.name
        if not name.lower().endswith((".jar", ".zip")):
            print(f"Ignoré (extension non .jar/.zip): {name}")
            continue
        relpath = f"{args.kind}/{name}"
        sha = sha256_file(src)
        size = src.stat().st_size
        # Si le même mod (même chemin) existe déjà avec le même hash, on ne fait rien.
        old = files_by_path.get(relpath)
        if old and old.get("sha256") == sha and old.get("size") == size:
            print(f"Déjà à jour : {relpath}")
            continue
        asset = safe_asset_name(idx, name)
        while asset in used_assets:
            idx += 1
            asset = safe_asset_name(idx, name)
        idx += 1
        # remplace un asset existant du même chemin si présent
        if old and old.get("asset") in existing:
            try:
                gh.delete_asset(existing[old["asset"]]["id"])
                existing.pop(old["asset"], None)
            except Exception as e:  # noqa: BLE001
                print("Attention: ancien asset non supprimé:", e)
        print(f"Upload de {name} ({size/1048576:.1f} Mo) → {asset} ...")
        up = gh.upload_asset(release_id, asset, str(src), label=relpath)
        used_assets.add(asset)
        entry = {
            "path": relpath,
            "size": size,
            "sha256": sha,
            "asset": asset,
            "url": MANIFEST_URL_TEMPLATE.format(repo=repo, tag=tag, asset=quote(asset)),
        }
        files_by_path[relpath] = entry
        changes.append(("+" if not old else "~") + relpath)

    # 2) Retraits
    for rp in remove_paths:
        if rp in files_by_path:
            del files_by_path[rp]
            changes.append("-" + rp)
        else:
            print(f"Introuvable dans le manifeste (déjà retiré ?): {rp}")

    m["files"] = sorted(files_by_path.values(), key=lambda x: x["path"])
    save_manifest(m)
    print(f"{len(m['files'])} fichiers dans le manifeste. Changements: {', '.join(changes) if changes else 'aucun'}")

    msg = args.message or ("pack: mise à jour des mods (" + ", ".join(changes[:5]) + (")" if len(changes) <= 5 else ", …)") if changes else "pack: aucune modification")
    git_commit_push(msg, push=not args.no_push)


if __name__ == "__main__":
    main()
