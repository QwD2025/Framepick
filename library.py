"""Local catalogue. Media files are opened read-only."""
from __future__ import annotations

import ctypes
import hashlib
import os
import random
import sqlite3
import time
from pathlib import Path


VIDEO = set(".mp4 .mov .m4v .mkv .webm .avi .mpg .mpeg .mts .m2ts .ts .wmv .3gp .flv".split())
IMAGE = set(".jpg .jpeg .jfif .png .bmp .webp .tif .tiff .gif".split())


def volume(path):
    drive = os.path.splitdrive(str(path))[0]
    if os.name != "nt" or len(drive) != 2:
        return ""
    serial = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        drive + "\\", None, 0, ctypes.byref(serial), None, None, None, 0
    )
    return f"{serial.value:08x}" if ok else ""


def locate(lib):
    path = Path(lib["path"])
    serial = lib["volume"]
    if path.is_dir() and (not serial or volume(path) == serial):
        return path
    if serial and os.name == "nt":
        drives = ctypes.windll.kernel32.GetLogicalDrives()
        for i in range(26):
            if drives & (1 << i):
                root = chr(65 + i) + ":\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) in (2, 3) and volume(root) == serial:
                    candidate = Path(root, *path.parts[1:])
                    if candidate.is_dir():
                        return candidate
    return None


def connect(path):
    db = sqlite3.connect(path, timeout=12)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


class Catalogue:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "library.sqlite3"
        self.db = connect(self.path)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS libraries (
                id INTEGER PRIMARY KEY, path TEXT NOT NULL COLLATE NOCASE, volume TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS media (
                id INTEGER PRIMARY KEY, lib INTEGER NOT NULL REFERENCES libraries,
                rel TEXT NOT NULL COLLATE NOCASE, kind TEXT NOT NULL, size INTEGER NOT NULL,
                mtime INTEGER NOT NULL, sig TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1,
                star INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS watch (
                media INTEGER PRIMARY KEY REFERENCES media(id), ms INTEGER NOT NULL DEFAULT 0,
                views INTEGER NOT NULL DEFAULT 0, cover BLOB
            );
            CREATE INDEX IF NOT EXISTS by_path ON media(lib,rel);
            CREATE INDEX IF NOT EXISTS by_sig ON media(lib,sig,size);
            CREATE TABLE IF NOT EXISTS marks (
                id INTEGER PRIMARY KEY, media INTEGER NOT NULL REFERENCES media,
                ms INTEGER NOT NULL, title TEXT NOT NULL DEFAULT '', picture BLOB,
                UNIQUE(media,ms)
            );
        """)

    def setting(self, key, default=""):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def save(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, str(value)))

    def library(self):
        return self.db.execute("SELECT * FROM libraries WHERE id=?",
                               (self.setting("library"),)).fetchone()

    def choose(self, path):
        path = Path(path).resolve()
        serial = volume(path)
        tail = path.parts[1:]
        match = None
        for row in self.db.execute("SELECT * FROM libraries WHERE volume=?", (serial,)):
            prev = Path(row["path"])
            if path == prev or (serial and Path(*tail) == Path(*prev.parts[1:])):
                match = row["id"]
                break
        with self.db:
            if match is None:
                match = self.db.execute("INSERT INTO libraries(path,volume) VALUES (?,?)",
                                        (str(path), serial)).lastrowid
            else:
                self.db.execute("UPDATE libraries SET path=? WHERE id=?", (str(path), match))
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('library',?)", (str(match),))
        return self.library()

    def items(self, lib):
        return self.db.execute("SELECT id,rel,kind,star FROM media WHERE lib=? AND available=1",
                               (lib,)).fetchall()

    def bookmarks(self, lib):
        return self.db.execute("""
            SELECT b.id,b.media,b.title,b.ms,m.rel,m.kind,m.available
            FROM marks b JOIN media m ON m.id=b.media WHERE m.lib=? ORDER BY b.id DESC
        """, (lib,)).fetchall()

    def collection(self, lib, mode):
        if mode == "marks":
            return [dict(r) for r in self.bookmarks(lib)]
        return [dict(r) for r in self.db.execute("""
            SELECT id,id AS media,rel,kind,available,'' AS title,NULL AS ms
            FROM media WHERE lib=? AND star=1 ORDER BY rel COLLATE NOCASE
        """,(lib,))]

    def unsave_card(self, item):
        with self.db:
            if item["ms"] is None:
                self.db.execute("UPDATE media SET star=0 WHERE id=?", (item["media"],))
                return None
            mark = self.db.execute("SELECT picture FROM marks WHERE media=? AND ms=?",
                                   (item["media"],item["ms"])).fetchone()
            self.db.execute("DELETE FROM marks WHERE media=? AND ms=?", (item["media"],item["ms"]))
            return mark[0] if mark else None

    def restore_card(self, item, picture):
        with self.db:
            if item["ms"] is None:
                self.db.execute("UPDATE media SET star=1 WHERE id=?", (item["media"],))
                return item["media"]
            values = (item["media"],item["ms"],item["title"],picture)
            self.db.execute("INSERT OR IGNORE INTO marks(id,media,ms,title,picture) VALUES (?,?,?,?,?)",
                            (item["id"], *values))
            # SQLite can reuse the deleted row ID. Keep the (file, time) identity.
            self.db.execute("INSERT OR IGNORE INTO marks(media,ms,title,picture) VALUES (?,?,?,?)",values)
            return self.db.execute("SELECT id FROM marks WHERE media=? AND ms=?",values[:2]).fetchone()[0]

    def toggle_star(self, mid):
        with self.db:
            self.db.execute("UPDATE media SET star=1-star WHERE id=?", (mid,))

    def mark(self, mid, ms, picture):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO marks(media,ms,picture) VALUES (?,?,?)",
                            (mid, ms, picture))


def signature(path, size):
    # Bounded reads also work on removable filesystems without stable file IDs.
    h = hashlib.blake2b(digest_size=20)
    with path.open("rb") as f:
        for offset in sorted({0, max(0, size // 2 - 2048), max(0, size - 4096)}):
            f.seek(offset)
            h.update(f.read(4096))
    return h.hexdigest()


def scan(db_path, lib, root, stop, progress):
    db = connect(db_path)
    # Back-to-back refreshes can share one Windows wall-clock tick.
    token = random.getrandbits(63)
    found = errors = 0
    last_flush = time.monotonic()
    dirs = [root]
    try:
        while dirs and not stop.is_set():
            parent = dirs.pop()
            try:
                with os.scandir(parent) as entries:
                    for entry in entries:
                        if stop.is_set():
                            break
                        try:
                            if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                dirs.append(Path(entry.path))
                                continue
                            path = Path(entry.path)
                            ext = path.suffix.lower()
                            if ext not in VIDEO and ext not in IMAGE:
                                continue
                            st = entry.stat()
                            rel = path.relative_to(root).as_posix()
                            row = db.execute("""
                                SELECT * FROM media WHERE lib=? AND rel=?
                                ORDER BY available DESC,seen DESC LIMIT 1
                            """, (lib, rel)).fetchone()
                            if row and (row["size"],row["mtime"]) == (st.st_size,st.st_mtime_ns):
                                mid = row["id"]
                            else:
                                sig = signature(path, st.st_size)
                                if row and row["sig"] == sig and row["size"] == st.st_size:
                                    mid = row["id"]
                                else:
                                    candidates = db.execute(
                                        "SELECT id,rel FROM media WHERE lib=? AND size=? AND sig=?",
                                        (lib, st.st_size, sig)).fetchall()
                                    missing = [r for r in candidates if r["rel"].casefold() == rel.casefold()
                                               or not (root / r["rel"]).exists()]
                                    if row:
                                        db.execute("UPDATE media SET available=0 WHERE id=?", (row["id"],))
                                    if len(missing) == 1:
                                        mid = missing[0]["id"]
                                    else:
                                        mid = db.execute("""
                                            INSERT INTO media(lib,rel,kind,size,mtime,sig)
                                            VALUES (?,?,?,?,?,?)""", (lib, rel,
                                            "video" if ext in VIDEO else "image", st.st_size,
                                            st.st_mtime_ns, sig)).lastrowid
                            db.execute("UPDATE media SET rel=?,mtime=?,available=1,seen=? WHERE id=?",
                                       (rel, st.st_mtime_ns, token, mid))
                            found += 1
                        except OSError:
                            errors += 1
                        if found == 1 or found % 128 == 0 or time.monotonic() - last_flush > .35:
                            db.commit()
                            progress(found)
                            last_flush = time.monotonic()
            except OSError:
                errors += 1
        if not stop.is_set() and not errors and root.is_dir():
            db.execute("UPDATE media SET available=0 WHERE lib=? AND seen<>? AND available=1",
                       (lib, token))
        db.commit()
        return found, errors
    finally:
        db.close()


def random_start(duration):
    duration = max(0, duration)
    reserve = min(30000, max(1500, duration // 8))
    return random.randint(0, max(0, duration - reserve))


class Deck:
    """Shuffle each medium separately so the mix is independent of folder sizes."""
    def __init__(self):
        self.remaining = {}
        self.members = {}

    def draw(self, groups, video_percent, previous=None):
        keys = [k for k, ids in groups.items() if ids]
        if not keys:
            return None
        key = ("video" if random.randrange(100) < video_percent else "image") if len(keys) == 2 else keys[0]
        ids = set(groups[key])
        old = self.members.get(key, set())
        bag = [i for i in self.remaining.get(key, []) if i in ids]
        added = list(ids - old)
        if added:
            bag.extend(added)
            random.shuffle(bag)
        if not bag:
            bag = list(ids)
            random.shuffle(bag)
        if len(bag) > 1 and bag[-1] == previous:
            bag[0], bag[-1] = bag[-1], bag[0]
        self.members[key], self.remaining[key] = ids, bag
        return bag.pop()
