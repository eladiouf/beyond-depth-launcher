"""Lecture / écriture NBT minimale pour précharger des serveurs dans servers.dat.

Minecraft stocke la liste des serveurs dans un fichier NBT (non compressé) :
    TAG_Compound("") {
        TAG_List("servers", TAG_Compound) [
            { name: "...", ip: "host:port", acceptTextures: 1b, ... }
        ]
    }
On parse/écrit tous les types NBT standards pour préserver les serveurs existants.
"""
from __future__ import annotations

import gzip
import os
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import sources

TAG_END = 0
TAG_BYTE = 1
TAG_SHORT = 2
TAG_INT = 3
TAG_LONG = 4
TAG_FLOAT = 5
TAG_DOUBLE = 6
TAG_BYTE_ARRAY = 7
TAG_STRING = 8
TAG_LIST = 9
TAG_COMPOUND = 10
TAG_INT_ARRAY = 11
TAG_LONG_ARRAY = 12


class NBTError(Exception):
    pass


@dataclass
class TagList:
    elem_type: int
    items: list


class _Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.p = 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > len(self.d):
            raise NBTError("fin de fichier NBT inattendue")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def u8(self) -> int:
        return self.take(1)[0]

    def i8(self) -> int:
        return struct.unpack(">b", self.take(1))[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def i16(self) -> int:
        return struct.unpack(">h", self.take(2))[0]

    def i32(self) -> int:
        return struct.unpack(">i", self.take(4))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self.take(8))[0]

    def f32(self) -> float:
        return struct.unpack(">f", self.take(4))[0]

    def f64(self) -> float:
        return struct.unpack(">d", self.take(8))[0]

    def string(self) -> str:
        n = self.u16()
        return self.take(n).decode("utf-8", errors="replace")

    def payload(self, tid: int) -> Any:
        if tid == TAG_BYTE:
            return self.i8()
        if tid == TAG_SHORT:
            return self.i16()
        if tid == TAG_INT:
            return self.i32()
        if tid == TAG_LONG:
            return self.i64()
        if tid == TAG_FLOAT:
            return self.f32()
        if tid == TAG_DOUBLE:
            return self.f64()
        if tid == TAG_BYTE_ARRAY:
            n = self.i32()
            return self.take(n)
        if tid == TAG_STRING:
            return self.string()
        if tid == TAG_LIST:
            et = self.u8()
            n = self.i32()
            if n < 0 or n > len(self.d) + 1:
                raise NBTError("longueur de liste NBT invalide")
            if et == TAG_END or n == 0:
                return TagList(et, [])
            return TagList(et, [self.payload(et) for _ in range(n)])
        if tid == TAG_COMPOUND:
            out: dict[str, tuple[int, Any]] = {}
            while True:
                t = self.u8()
                if t == TAG_END:
                    break
                name = self.string()
                out[name] = (t, self.payload(t))
            return out
        if tid == TAG_INT_ARRAY:
            n = self.i32()
            if n < 0 or n > len(self.d) // 4 + 1:
                raise NBTError("longueur de tableau NBT invalide")
            return [self.i32() for _ in range(n)]
        if tid == TAG_LONG_ARRAY:
            n = self.i32()
            if n < 0 or n > len(self.d) // 8 + 1:
                raise NBTError("longueur de tableau NBT invalide")
            return [self.i64() for _ in range(n)]
        raise NBTError(f"type NBT inconnu: {tid}")


class _Writer:
    def __init__(self):
        self.b = bytearray()

    def raw(self, data: bytes):
        self.b += data

    def string(self, s: str):
        raw = s.encode("utf-8")
        if len(raw) > 65535:
            raise NBTError("chaîne NBT trop longue")
        self.b += struct.pack(">H", len(raw)) + raw

    def payload(self, tid: int, value: Any):
        if tid == TAG_BYTE:
            self.b += struct.pack(">b", int(value))
        elif tid == TAG_SHORT:
            self.b += struct.pack(">h", int(value))
        elif tid == TAG_INT:
            self.b += struct.pack(">i", int(value))
        elif tid == TAG_LONG:
            self.b += struct.pack(">q", int(value))
        elif tid == TAG_FLOAT:
            self.b += struct.pack(">f", float(value))
        elif tid == TAG_DOUBLE:
            self.b += struct.pack(">d", float(value))
        elif tid == TAG_BYTE_ARRAY:
            raw = bytes(value)
            self.b += struct.pack(">i", len(raw)) + raw
        elif tid == TAG_STRING:
            self.string(str(value))
        elif tid == TAG_LIST:
            assert isinstance(value, TagList)
            self.b += struct.pack(">Bi", value.elem_type, len(value.items))
            for item in value.items:
                self.payload(value.elem_type, item)
        elif tid == TAG_COMPOUND:
            assert isinstance(value, dict)
            for name, (t, v) in value.items():
                self.b.append(t & 0xFF)
                self.string(name)
                self.payload(t, v)
            self.b.append(TAG_END)
        elif tid == TAG_INT_ARRAY:
            self.b += struct.pack(">i", len(value))
            for v in value:
                self.b += struct.pack(">i", int(v))
        elif tid == TAG_LONG_ARRAY:
            self.b += struct.pack(">i", len(value))
            for v in value:
                self.b += struct.pack(">q", int(v))
        else:
            raise NBTError(f"type NBT inconnu: {tid}")


def read_nbt_file(path: Path) -> dict:
    data = Path(path).read_bytes()
    gz = data[:2] == b"\x1f\x8b"
    if gz:
        data = gzip.decompress(data)
    r = _Reader(data)
    tid = r.u8()
    if tid != TAG_COMPOUND:
        raise NBTError("la racine NBT n'est pas un compound")
    name = r.string()
    value = r.payload(tid)
    return {"name": name, "tag": tid, "value": value, "gzip": gz}


def write_nbt_file(path: Path, root: dict) -> None:
    w = _Writer()
    w.b.append(int(root.get("tag", TAG_COMPOUND)) & 0xFF)
    w.string(str(root.get("name", "")))
    w.payload(int(root.get("tag", TAG_COMPOUND)), root["value"])
    data = bytes(w.b)
    if root.get("gzip"):
        data = gzip.compress(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _normalize_address(addr: str) -> tuple[str, int] | None:
    addr = (addr or "").strip()
    if not addr:
        return None
    if addr.startswith("["):  # IPv6 [::1]:25565
        host, _, rest = addr[1:].partition("]")
        port = 25565
        if rest.startswith(":"):
            try:
                port = int(rest[1:])
            except ValueError:
                port = 25565
        return host.lower(), port
    if addr.count(":") == 1:
        host, port_s = addr.rsplit(":", 1)
        try:
            return host.lower(), int(port_s)
        except ValueError:
            return addr.lower(), 25565
    return addr.lower(), 25565


def _server_ip(entry: Any) -> str | None:
    if not isinstance(entry, dict):
        return None
    tag = entry.get("ip")
    if tag and tag[0] == TAG_STRING:
        return str(tag[1])
    return None


def _new_server_entry(ip: str, name: str) -> dict:
    return {
        "ip": (TAG_STRING, ip),
        "name": (TAG_STRING, name),
        "acceptTextures": (TAG_BYTE, 1),
    }


def ensure_server(path: Path, ip: str, name: str) -> bool:
    """Ajoute le serveur (ip, name) à servers.dat s'il n'y est pas déjà.

    Préserve tous les autres serveurs et champs existants. Retourne True si le fichier
    a été modifié. En cas de fichier corrompu, une sauvegarde .bak est créée.
    """
    path = Path(path)
    target = _normalize_address(ip)
    if target is None:
        return False
    root: dict = {"name": "", "tag": TAG_COMPOUND, "value": {"servers": (TAG_LIST, TagList(TAG_COMPOUND, []))}, "gzip": False}
    if path.is_file() and path.stat().st_size > 0:
        try:
            root = read_nbt_file(path)
            if not isinstance(root.get("value"), dict):
                raise NBTError("compound racine invalide")
        except Exception:  # noqa: BLE001
            try:
                backup = path.with_name(path.name + ".bak")
                shutil.copy2(path, backup)
            except OSError:
                pass
            root = {"name": "", "tag": TAG_COMPOUND, "value": {"servers": (TAG_LIST, TagList(TAG_COMPOUND, []))}, "gzip": False}
    comp: dict = root["value"]
    tag = comp.get("servers")
    if tag is None or tag[0] != TAG_LIST or not isinstance(tag[1], TagList):
        comp["servers"] = (TAG_LIST, TagList(TAG_COMPOUND, []))
        tag = comp["servers"]
    tlist: TagList = tag[1]
    if tlist.elem_type != TAG_COMPOUND:
        tlist = TagList(TAG_COMPOUND, [])
        comp["servers"] = (TAG_LIST, tlist)
    entries = tlist.items
    for entry in entries:
        existing_ip = _server_ip(entry)
        if existing_ip is not None and _normalize_address(existing_ip) == target:
            return False  # déjà présent : on ne modifie rien (ni ordre, ni nom, ni icône)
    entries.insert(0, _new_server_entry(ip, name))
    write_nbt_file(path, root)
    return True


def ensure_default_servers(game_dir: Path) -> int:
    """Ajoute tous les serveurs par défaut (sources.DEFAULT_SERVERS) dans <game_dir>/servers.dat."""
    changed = 0
    for srv in getattr(sources, "DEFAULT_SERVERS", []):
        try:
            if ensure_server(Path(game_dir) / "servers.dat", srv["ip"], srv["name"]):
                changed += 1
        except Exception:  # noqa: BLE001
            pass
    return changed
