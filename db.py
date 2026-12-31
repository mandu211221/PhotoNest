"""PhotoNest - 데이터베이스 계층 (SQLite, WAL)"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import netpaths

BASE_DIR = Path(__file__).resolve().parent
# PyInstaller로 묶은 실행 파일에서는 읽기 전용 자원(모델, 아이콘)이 _MEIPASS 안에 풀린다.
FROZEN = bool(getattr(sys, "frozen", False))
RES_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))


def _dir_writable(p: Path) -> bool:
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _resolve_data_dir() -> tuple[Path, str]:
    """쓰기 가능한 데이터 폴더와 실행 형태를 정한다.

    - PHOTONEST_DATA_DIR 환경 변수가 있으면 그곳 (테스트/고급용)
    - 소스에서 직접 실행: <프로젝트>/data  (dev)
    - 포터블 빌드(exe 옆에 portable.flag): <exe 폴더>/data  (portable, 쓰기 불가면 설치형으로 대체)
    - 설치형 빌드: %LOCALAPPDATA%\\PhotoNest\\data  (installed)
    """
    env = os.environ.get("PHOTONEST_DATA_DIR", "").strip()
    if env:
        return Path(env), "custom"
    if not FROZEN:
        return BASE_DIR / "data", "dev"
    exe_dir = Path(sys.executable).resolve().parent
    if (exe_dir / "portable.flag").exists():
        d = exe_dir / "data"
        if _dir_writable(d):
            return d, "portable"
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "PhotoNest" / "data", "installed"


DATA_DIR, DATA_MODE = _resolve_data_dir()
DB_PATH = DATA_DIR / "library.db"
THUMB_DIR = DATA_DIR / "thumbs"
BACKUP_DIR = DATA_DIR / "backups"
QUARANTINE_DIR = DATA_DIR / "quarantine"
SETTINGS_PATH = DATA_DIR / "settings.json"

DEFAULT_SETTINGS = {
    "nas_host": "",            # 예: 192.168.0.10 또는 nas.local
    "nas_share": "photo",      # 시놀로지 공유 폴더 이름
    "nas_port": 5006,          # 시놀로지 WebDAV(HTTPS) 기본 포트
    "backup_root": "",         # 원본 백업 대상 폴더 (예: \\NAS\photo\PhotoNest)
    "catalog_backup_dir": "",  # 카탈로그 백업 폴더 (비우면 data/backups)
    "dup_threshold": 6,        # 유사 중복 판정 해밍 거리 (0~12)
    "thumb_workers": 4,
    "auto_update_check": True,  # 시작 시 GitHub에서 새 버전 자동 확인
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS roots(
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE,
  label TEXT,
  added_at INTEGER,
  last_scan INTEGER
);
CREATE TABLE IF NOT EXISTS photos(
  id INTEGER PRIMARY KEY,
  root_id INTEGER,
  path TEXT UNIQUE,
  rel TEXT,
  name TEXT,
  ext TEXT,
  size INTEGER,
  mtime_ns INTEGER,
  width INTEGER,
  height INTEGER,
  taken_at INTEGER,
  taken_src TEXT,
  camera TEXT,
  lens TEXT,
  iso TEXT,
  fnum TEXT,
  exposure TEXT,
  focal TEXT,
  lat REAL,
  lon REAL,
  qhash TEXT,
  sha256 TEXT,
  dhash INTEGER,
  live_path TEXT,
  live_kind TEXT,
  live_len INTEGER,
  favorite INTEGER DEFAULT 0,
  missing INTEGER DEFAULT 0,
  added_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_photos_taken ON photos(taken_at DESC);
CREATE INDEX IF NOT EXISTS idx_photos_qhash ON photos(qhash);
CREATE INDEX IF NOT EXISTS idx_photos_root ON photos(root_id);
CREATE TABLE IF NOT EXISTS tags(
  id INTEGER PRIMARY KEY,
  name TEXT UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS photo_tags(
  photo_id INTEGER NOT NULL,
  tag_id INTEGER NOT NULL,
  PRIMARY KEY(photo_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_photo_tags_tag ON photo_tags(tag_id);
CREATE TABLE IF NOT EXISTS backups(
  id INTEGER PRIMARY KEY,
  created_at INTEGER,
  kind TEXT,
  path TEXT,
  size INTEGER,
  note TEXT
);
CREATE TABLE IF NOT EXISTS backup_files(
  photo_id INTEGER PRIMARY KEY,
  root_label TEXT,
  rel TEXT,
  sha256 TEXT,
  size INTEGER,
  backed_up_at INTEGER
);
CREATE TABLE IF NOT EXISTS people(
  id INTEGER PRIMARY KEY,
  name TEXT,
  centroid BLOB,
  count INTEGER DEFAULT 0,
  cover_face_id INTEGER,
  hidden INTEGER DEFAULT 0,
  created_at INTEGER
);
CREATE TABLE IF NOT EXISTS faces(
  id INTEGER PRIMARY KEY,
  photo_id INTEGER NOT NULL,
  x REAL, y REAL, w REAL, h REAL,
  score REAL,
  vec BLOB,
  person_id INTEGER,
  crop TEXT
);
CREATE INDEX IF NOT EXISTS idx_faces_photo ON faces(photo_id);
CREATE INDEX IF NOT EXISTS idx_faces_person ON faces(person_id);
CREATE TABLE IF NOT EXISTS animals(
  id INTEGER PRIMARY KEY,
  photo_id INTEGER NOT NULL,
  label TEXT NOT NULL,
  conf REAL,
  x REAL, y REAL, w REAL, h REAL
);
CREATE INDEX IF NOT EXISTS idx_animals_photo ON animals(photo_id);
CREATE INDEX IF NOT EXISTS idx_animals_label ON animals(label);
CREATE TABLE IF NOT EXISTS ai_done(
  photo_id INTEGER PRIMARY KEY,
  done_at INTEGER,
  face_count INTEGER,
  has_animal INTEGER
);
"""

# 얼굴/동물 인식 라벨 (COCO 동물 10종)
ANIMAL_LABELS = {
    "bird": "새", "cat": "고양이", "dog": "개", "horse": "말", "sheep": "양",
    "cow": "소", "elephant": "코끼리", "bear": "곰", "zebra": "얼룩말", "giraffe": "기린",
}


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


MIGRATIONS = {
    "live_path": "TEXT",
    "live_kind": "TEXT",
    "live_len": "INTEGER",
}


def init_db() -> sqlite3.Connection:
    conn = connect()
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(photos)")}
    for col, typ in MIGRATIONS.items():
        if col not in cols:
            conn.execute(f"ALTER TABLE photos ADD COLUMN {col} {typ}")
    conn.commit()
    return conn


# ---------------------------------------------------------------- settings
def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        if SETTINGS_PATH.exists():
            s.update(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
    except Exception:
        pass
    return s


def save_settings(s: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- roots / photos
def add_root(conn: sqlite3.Connection, path: str, label: str | None = None) -> int | None:
    norm = netpaths.normalize_path(path)
    if not norm:
        return None
    p = Path(norm)
    label = label or p.name or norm
    # Windows 경로는 대소문자를 구분하지 않으므로 같은 폴더를 다르게 입력해도 하나로 본다.
    row = conn.execute("SELECT id FROM roots WHERE path=? COLLATE NOCASE", (norm,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT OR IGNORE INTO roots(path, label, added_at) VALUES(?,?,?)",
            (norm, label, int(time.time())),
        )
        conn.commit()
        row = conn.execute("SELECT id FROM roots WHERE path=? COLLATE NOCASE", (norm,)).fetchone()
    return row["id"] if row else None


def list_roots(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM roots ORDER BY id").fetchall()


def remove_root(conn: sqlite3.Connection, root_id: int) -> int:
    """라이브러리 폴더와 그 안의 사진 기록을 카탈로그에서 제거한다(원본 파일은 그대로)."""
    rows = conn.execute("SELECT id FROM photos WHERE root_id=?", (root_id,)).fetchall()
    ids = [r["id"] for r in rows]
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        q = ",".join("?" for _ in chunk)
        for table in ("photo_tags", "faces", "animals", "ai_done", "backup_files"):
            conn.execute(f"DELETE FROM {table} WHERE photo_id IN ({q})", chunk)
        conn.execute(f"DELETE FROM photos WHERE id IN ({q})", chunk)
    conn.execute("DELETE FROM roots WHERE id=?", (root_id,))
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM photo_tags)")
    conn.commit()
    return len(ids)


def photo_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"]


# (id, name, taken_at, favorite, lat, lon, width, height, path, ext, size, camera, live_kind)
PHOTO_COLS = "id, name, taken_at, favorite, lat, lon, width, height, path, ext, size, camera, live_kind"


def load_photos(conn: sqlite3.Connection, fav_only: bool = False, tag: str | None = None,
                query: str = "", person_id: int | None = None, animal: str | None = None,
                live_only: bool = False, gps_only: bool = False) -> list[tuple]:
    sql = f"SELECT DISTINCT p.{PHOTO_COLS.replace(', ', ', p.')} FROM photos p"
    where = ["p.missing=0"]
    args: list = []
    join = ""
    if tag:
        join += " JOIN photo_tags pt ON pt.photo_id=p.id JOIN tags t ON t.id=pt.tag_id"
        where.append("t.name = ?")
        args.append(tag)
    if person_id is not None:
        join += " JOIN faces f ON f.photo_id=p.id"
        where.append("f.person_id = ?")
        args.append(person_id)
    if animal:
        join += " JOIN animals a ON a.photo_id=p.id"
        where.append("a.label = ?")
        args.append(animal)
    if live_only:
        where.append("p.live_kind IS NOT NULL")
    if gps_only:
        where.append("p.lat IS NOT NULL AND p.lon IS NOT NULL")
    if fav_only:
        where.append("p.favorite=1")
    if query:
        like = f"%{query}%"
        join += " LEFT JOIN photo_tags pt2 ON pt2.photo_id=p.id LEFT JOIN tags t2 ON t2.id=pt2.tag_id"
        where.append("(p.name LIKE ? OR p.camera LIKE ? OR p.path LIKE ? OR t2.name LIKE ?)")
        args += [like, like, like, like]
    sql += join + " WHERE " + " AND ".join(where) + " ORDER BY p.taken_at DESC, p.id DESC"
    return [tuple(r) for r in conn.execute(sql, args)]


# ---------------------------------------------------------------- AI: 사람 / 동물
def people_list(conn: sqlite3.Connection, hidden: bool = False) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT p.id, p.name, p.cover_face_id, p.hidden, COUNT(DISTINCT f.photo_id) cnt "
        "FROM people p JOIN faces f ON f.person_id=p.id WHERE p.hidden=? "
        "GROUP BY p.id HAVING cnt > 0 ORDER BY cnt DESC, p.id",
        (1 if hidden else 0,),
    ).fetchall()


def rename_person(conn: sqlite3.Connection, person_id: int, name: str) -> None:
    conn.execute("UPDATE people SET name=? WHERE id=?", (name.strip() or None, person_id))
    conn.commit()


def hide_person(conn: sqlite3.Connection, person_id: int) -> None:
    conn.execute("UPDATE people SET hidden=1 WHERE id=?", (person_id,))
    conn.commit()


def unhide_person(conn: sqlite3.Connection, person_id: int) -> None:
    conn.execute("UPDATE people SET hidden=0 WHERE id=?", (person_id,))
    conn.commit()


def set_person_cover(conn: sqlite3.Connection, person_id: int, face_id: int) -> None:
    conn.execute("UPDATE people SET cover_face_id=? WHERE id=?", (face_id, person_id))
    conn.commit()


def merge_people(conn: sqlite3.Connection, src_id: int, dst_id: int) -> None:
    """src 사람을 dst 사람으로 합치고 평균 임베딩(centroid)을 다시 계산."""
    if src_id == dst_id:
        return
    conn.execute("UPDATE faces SET person_id=? WHERE person_id=?", (dst_id, src_id))
    conn.execute("UPDATE people SET hidden=1 WHERE id=?", (src_id,))
    conn.execute("DELETE FROM people WHERE id=?", (src_id,))
    _recompute_centroid(conn, dst_id)
    conn.commit()


def _recompute_centroid(conn: sqlite3.Connection, person_id: int) -> None:
    import numpy as np
    rows = conn.execute("SELECT vec FROM faces WHERE person_id=? AND vec IS NOT NULL", (person_id,)).fetchall()
    if not rows:
        return
    arr = np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows]).astype(np.float32)
    mean = arr.mean(axis=0)
    n = float(np.linalg.norm(mean)) or 1.0
    conn.execute("UPDATE people SET centroid=?, count=? WHERE id=?", ((mean / n).astype(np.float32).tobytes(), len(rows), person_id))


def correct_animal(conn, ids, old, new):
    if old not in ANIMAL_LABELS or (new is not None and new not in ANIMAL_LABELS):
        raise ValueError("지원하지 않는 동물 종류입니다.")
    with conn:
        if new is None:
            conn.executemany("DELETE FROM animals WHERE photo_id=? AND label=?",
                             ((pid, old) for pid in ids))
            conn.executemany("UPDATE ai_done SET has_animal=EXISTS("
                             "SELECT 1 FROM animals WHERE photo_id=?) WHERE photo_id=?",
                             ((pid, pid) for pid in ids))
        else:
            conn.executemany("UPDATE animals SET label=?, conf=1 WHERE photo_id=? AND label=?",
                             ((new, pid, old) for pid in ids))


def animals_list(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT a.label, COUNT(DISTINCT a.photo_id) cnt, MAX(a.conf) best_conf FROM animals a "
        "JOIN photos p ON p.id=a.photo_id AND p.missing=0 GROUP BY a.label ORDER BY cnt DESC"
    ).fetchall()
    out = []
    for r in rows:
        cover = conn.execute(
            "SELECT a.photo_id FROM animals a JOIN photos p ON p.id=a.photo_id AND p.missing=0 "
            "WHERE a.label=? ORDER BY a.conf DESC LIMIT 1", (r["label"],)
        ).fetchone()
        out.append({"label": r["label"], "name": ANIMAL_LABELS.get(r["label"], r["label"]),
                    "count": r["cnt"], "cover": cover["photo_id"] if cover else None})
    return out


def photo_ai_info(conn: sqlite3.Connection, photo_id: int) -> dict:
    people = conn.execute(
        "SELECT DISTINCT p.id, p.name FROM faces f JOIN people p ON p.id=f.person_id "
        "WHERE f.photo_id=? AND p.hidden=0 ORDER BY p.id", (photo_id,)
    ).fetchall()
    animals = conn.execute(
        "SELECT label, MAX(conf) c FROM animals WHERE photo_id=? GROUP BY label ORDER BY c DESC", (photo_id,)
    ).fetchall()
    face_count = conn.execute("SELECT COUNT(*) c FROM faces WHERE photo_id=?", (photo_id,)).fetchone()["c"]
    return {
        "people": [(r["id"], r["name"]) for r in people],
        "animals": [(r["label"], ANIMAL_LABELS.get(r["label"], r["label"]), r["c"]) for r in animals],
        "face_count": face_count,
    }


def ai_stats(conn: sqlite3.Connection) -> dict:
    total = conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"]
    done = conn.execute(
        "SELECT COUNT(*) c FROM ai_done d JOIN photos p ON p.id=d.photo_id AND p.missing=0"
    ).fetchone()["c"]
    people = conn.execute(
        "SELECT COUNT(DISTINCT person_id) c FROM faces f JOIN people p ON p.id=f.person_id AND p.hidden=0"
    ).fetchone()["c"]
    animal_photos = conn.execute(
        "SELECT COUNT(DISTINCT a.photo_id) c FROM animals a JOIN photos p ON p.id=a.photo_id AND p.missing=0"
    ).fetchone()["c"]
    return {"total": total, "done": done, "pending": max(0, total - done),
            "people": people, "animal_photos": animal_photos}


def reset_ai(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM faces")
    conn.execute("DELETE FROM animals")
    conn.execute("DELETE FROM ai_done")
    conn.execute("DELETE FROM people")
    conn.commit()


def get_photo(conn: sqlite3.Connection, photo_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()


def set_favorite(conn: sqlite3.Connection, ids: list[int], fav: bool) -> None:
    conn.executemany("UPDATE photos SET favorite=? WHERE id=?", [(1 if fav else 0, i) for i in ids])
    conn.commit()


def toggle_favorite(conn: sqlite3.Connection, photo_id: int) -> bool:
    row = conn.execute("SELECT favorite FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not row:
        return False
    new = 0 if row["favorite"] else 1
    conn.execute("UPDATE photos SET favorite=? WHERE id=?", (new, photo_id))
    conn.commit()
    return bool(new)


# ---------------------------------------------------------------- tags
def tags_of(conn: sqlite3.Connection, photo_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT t.name FROM tags t JOIN photo_tags pt ON pt.tag_id=t.id WHERE pt.photo_id=? ORDER BY t.name",
        (photo_id,),
    ).fetchall()
    return [r["name"] for r in rows]


def all_tags(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    rows = conn.execute(
        "SELECT t.name, COUNT(pt.photo_id) c FROM tags t JOIN photo_tags pt ON pt.tag_id=t.id "
        "GROUP BY t.id ORDER BY c DESC, t.name"
    ).fetchall()
    return [(r["name"], r["c"]) for r in rows]


def add_tag(conn: sqlite3.Connection, photo_ids: list[int], name: str) -> None:
    name = name.strip().lstrip("#")
    if not name:
        return
    conn.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (name,))
    tag_id = conn.execute("SELECT id FROM tags WHERE name=?", (name,)).fetchone()["id"]
    conn.executemany("INSERT OR IGNORE INTO photo_tags(photo_id, tag_id) VALUES(?,?)",
                     [(i, tag_id) for i in photo_ids])
    conn.commit()


def remove_tag(conn: sqlite3.Connection, photo_id: int, name: str) -> None:
    conn.execute(
        "DELETE FROM photo_tags WHERE photo_id=? AND tag_id=(SELECT id FROM tags WHERE name=?)",
        (photo_id, name),
    )
    # 마지막 사진에서 빠진 태그는 정리
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM photo_tags)")
    conn.commit()


def rename_tag(conn: sqlite3.Connection, old: str, new: str) -> None:
    new = new.strip().lstrip("#")
    if not new or new == old:
        return
    conn.execute("INSERT OR IGNORE INTO tags(name) VALUES(?)", (new,))
    new_id = conn.execute("SELECT id FROM tags WHERE name=?", (new,)).fetchone()["id"]
    conn.execute(
        "INSERT OR IGNORE INTO photo_tags(photo_id, tag_id) "
        "SELECT photo_id, ? FROM photo_tags WHERE tag_id=(SELECT id FROM tags WHERE name=?)",
        (new_id, old),
    )
    conn.execute("DELETE FROM tags WHERE name=?", (old,))
    conn.commit()


def delete_tag(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("DELETE FROM photo_tags WHERE tag_id=(SELECT id FROM tags WHERE name=?)", (name,))
    conn.execute("DELETE FROM tags WHERE name=?", (name,))
    conn.commit()


# ---------------------------------------------------------------- backups log
def log_backup(conn: sqlite3.Connection, kind: str, path: str, size: int, note: str) -> None:
    conn.execute("INSERT INTO backups(created_at, kind, path, size, note) VALUES(?,?,?,?,?)",
                 (int(time.time()), kind, path, size, note))
    conn.commit()


def list_backups(conn: sqlite3.Connection, kind: str = "catalog") -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM backups WHERE kind=? ORDER BY created_at DESC", (kind,)).fetchall()
