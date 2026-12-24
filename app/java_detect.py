"""Détection d'une installation Java 17 (64 bits) déjà présente sur le PC."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from . import paths

_VERSION_RE = re.compile(r'version "([^"]+)"')


def _version_major(ver: str) -> int | None:
    parts = ver.split(".")
    try:
        major = int(re.match(r"\d+", parts[0]).group(0))
        if major == 1 and len(parts) > 1:
            major = int(re.match(r"\d+", parts[1]).group(0))
        return major
    except Exception:  # noqa: BLE001
        return None


def probe_java_home(home: str | os.PathLike, source: str = "system") -> dict | None:
    """Vérifie qu'un dossier Java contient bien un Java 17 64 bits utilisable.

    Retourne un dict {java_exe, home, version, major, source} ou None.
    """
    home = Path(home)
    bin_dir = home / "bin"
    javaw = bin_dir / "javaw.exe"
    java = bin_dir / "java.exe"
    if not (javaw.is_file() or java.is_file()):
        return None
    probe = java if java.is_file() else javaw
    out = ""
    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cp = subprocess.run(
            [str(probe), "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="ignore",
            timeout=8, creationflags=flags, startupinfo=si,
        )
        out = (cp.stdout or "") + "\n" + (cp.stderr or "")
    except Exception:  # noqa: BLE001
        return None
    m = _VERSION_RE.search(out)
    if not m:
        return None
    ver = m.group(1)
    major = _version_major(ver)
    if major != 17:
        return None
    low = out.lower()
    if not ("64-bit" in low or "amd64" in low or "x86_64" in low):
        return None
    launch = javaw if javaw.is_file() else java
    return {
        "java_exe": str(launch),
        "home": str(home),
        "version": ver,
        "major": 17,
        "source": source,
    }


def _candidate_homes() -> list[tuple[Path, str]]:
    """Construit la liste ordonnée des dossiers Java candidats."""
    cands: list[tuple[Path, str]] = []
    seen: set[str] = set()

    def add(home: str | os.PathLike | None, source: str):
        if not home:
            return
        try:
            p = Path(home).expanduser()
            key = os.path.normcase(str(p.resolve()))
        except Exception:  # noqa: BLE001
            return
        if key not in seen:
            seen.add(key)
            cands.append((p, source))

    # 1) JAVA_HOME
    add(os.environ.get("JAVA_HOME"), "JAVA_HOME")
    # 2) PATH (javaw puis java)
    for name in ("javaw", "java"):
        exe = shutil.which(name)
        if exe:
            add(Path(exe).resolve().parent.parent, "PATH")

    # 3) Dossiers d'installation classiques
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    home = Path.home()

    def add_children(root: Path, only17: bool = True, source: str = "system"):
        try:
            if not root.is_dir():
                return
            children = [p for p in root.iterdir() if p.is_dir()]
        except OSError:
            return
        if only17:
            children = [p for p in children if "17" in p.name]
        children.sort(key=lambda p: p.name, reverse=True)
        for p in children:
            add(p, source)

    # Java "historique" (Oracle / OpenJDK) : on filtre sur 17 pour éviter de sonder 1.8/21/24
    add_children(Path(pf) / "Java", only17=True)
    add_children(Path(pf86) / "Java", only17=True)
    for vendor in ("Eclipse Adoptium", "AdoptOpenJDK", "Zulu", "Amazon Corretto", "BellSoft", "Semeru", "OpenJDK", "Microsoft"):
        add_children(Path(pf) / vendor, only17=True)
    add_children(Path(local) / "Programs" / "Eclipse Adoptium", only17=True)
    add_children(Path(local) / "Programs" / "Java", only17=True)
    add_children(home / ".jdks", only17=True)
    # Android Studio / JetBrains embarquent parfois un JBR 17
    for direct in (Path(pf) / "Microsoft" / "jdk-17", Path(pf) / "Android" / "Android Studio" / "jbr"):
        if direct.is_dir():
            add(direct, "system")
    try:
        for jb in (Path(pf) / "JetBrains").glob("*"):
            jbr = jb / "jbr"
            if jbr.is_dir():
                add(jbr, "system")
    except OSError:
        pass
    return cands


def find_java17() -> dict | None:
    """Cherche un Java 17 64 bits déjà installé sur le PC. Retourne le premier trouvé."""
    for home, source in _candidate_homes():
        info = probe_java_home(home, source)
        if info:
            return info
    return None
