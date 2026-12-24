"""Point d'entrée : installateur, hub, synchronisation (--sync) et lancement (--play)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths, sources


def _safe_print(*a):
    try:
        print(*a, flush=True)
    except Exception:  # noqa: BLE001
        pass


def cli_install(install_dir: Path, username: str) -> int:
    from .installer import run_install

    last_pct = {"v": -1}

    def emit(ev: dict):
        t = ev.get("type")
        if t == "step":
            _safe_print(f"[étape {ev['index'] + 1}/4] {ev['state']}: {ev.get('detail', '')}")
        elif t == "progress":
            pct = int(round(ev.get("overall", 0) * 100))
            if pct != last_pct["v"]:
                last_pct["v"] = pct
                _safe_print(f"  {pct:3d}% — {ev.get('title', '')} — {ev.get('text', '')}")
        elif t == "done":
            _safe_print("TERMINÉ:", ev.get("summary"))
        elif t == "error":
            _safe_print("ERREUR:", ev.get("message"), "|", ev.get("detail"))

    try:
        run_install(install_dir, username, emit=emit)
        return 0
    except Exception:  # noqa: BLE001
        return 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if "--version" in args:
        _safe_print(f"Beyond Depth {sources.APP_VERSION} — pack {sources.PACK_VERSION}")
        return 0

    if "--cli-install" in args:
        install_dir = paths.get_install_dir()
        username = paths.default_username()
        if "--dir" in args:
            try:
                install_dir = Path(args[args.index("--dir") + 1]).expanduser()
            except IndexError:
                pass
        if "--username" in args:
            try:
                username = args[args.index("--username") + 1]
            except IndexError:
                pass
        return cli_install(install_dir, username)

    if "--sync" in args:
        if os.environ.get("BEYOND_DEPTH_SKIP_SYNC") == "1":
            return 0
        from .ui_sync import SyncWindow
        return SyncWindow(paths.get_install_dir(), mode="sync").run()

    if "--play" in args:
        install_dir = paths.get_install_dir()
        if not paths.launcher_exe(install_dir).is_file():
            try:
                from tkinter import messagebox
                messagebox.showerror(
                    "Beyond Depth",
                    "Beyond Depth n'est pas installé. Lance d'abord BeyondDepth-Setup.exe.",
                )
            except Exception:  # noqa: BLE001
                pass
            return 1
        from .ui_sync import SyncWindow
        return SyncWindow(install_dir, mode="play").run()

    install_dir = paths.get_install_dir()
    from .ui_main import MainWindow
    MainWindow(install_dir).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
