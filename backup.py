"""PhotoNest - 백업 & 복구: 카탈로그 스냅샷(zip) + 원본 사진 증분 백업/복구"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

import db

_SAFE_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _safe(name: str) -> str:
    return _SAFE_RE.sub("_", name).strip(" .") or "root"


def _sha256_with_copy(src: str, dst_tmp: Path, buf: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as fsrc, open(dst_tmp, "wb") as fdst:
        while True:
            b = fsrc.read(buf)
            if not b:
                break
            h.update(b)
            fdst.write(b)
    return h.hexdigest()


# ====================================================================== 카탈로그 백업 / 복구
def backup_catalog(conn: sqlite3.Connection, dest_dir: Path) -> dict:
    """태그·즐겨찾기·사람 이름·인덱스(DB) + 얼굴 크롭을 zip으로 스냅샷."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    zip_path = dest_dir / f"catalog-{stamp}.zip"
    tmp_db = dest_dir / f".snapshot-{stamp}.db"
    snap = sqlite3.connect(str(tmp_db))
    try:
        conn.backup(snap)
    finally:
        snap.close()
    manifest = {
        "app": "PhotoNest", "kind": "catalog", "version": 1, "created_at": int(time.time()),
        "photos": conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"],
        "tags": conn.execute("SELECT COUNT(*) c FROM tags").fetchone()["c"],
        "people": conn.execute("SELECT COUNT(*) c FROM people").fetchone()["c"],
    }
    faces_dir = db.DATA_DIR / "faces"
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(tmp_db, "library.db")
            z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
            if faces_dir.exists():
                for f in faces_dir.glob("*.jpg"):
                    z.write(f, f"faces/{f.name}")
    finally:
        tmp_db.unlink(missing_ok=True)
    size = zip_path.stat().st_size
    db.log_backup(conn, "catalog", str(zip_path), size, f"사진 {manifest['photos']:,}장 · 인물 {manifest['people']:,}명")
    return {"path": str(zip_path), "size": size, "manifest": manifest}


def validate_catalog_zip(zip_path: str) -> dict:
    """복구 전 검증. 문제 없으면 manifest 반환, 아니면 예외."""
    with zipfile.ZipFile(zip_path) as z:
        names = set(z.namelist())
        if "library.db" not in names:
            raise ValueError("카탈로그 DB(library.db)가 없는 파일입니다.")
        manifest = {}
        if "manifest.json" in names:
            try:
                manifest = json.loads(z.read("manifest.json").decode("utf-8"))
            except Exception:
                manifest = {}
        tmp = db.DATA_DIR / "restore-check.db"
        db.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(z.read("library.db"))
    try:
        c = sqlite3.connect(str(tmp))
        ok = c.execute("PRAGMA integrity_check").fetchone()[0]
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        c.close()
        if ok != "ok" or "photos" not in tables:
            raise ValueError("백업 파일의 DB가 손상되었거나 PhotoNest 카탈로그가 아닙니다.")
    finally:
        tmp.unlink(missing_ok=True)
    return manifest


def restore_catalog(conn: sqlite3.Connection, zip_path: str) -> dict:
    """열려 있는 DB 연결을 유지한 채 백업 내용으로 덮어쓴다 (SQLite backup API).
    파일을 교체하지 않으므로 Windows 에서 WAL 파일 잠금 문제가 없고, 다른 연결도 계속 살아 있다.
    복구 전 현재 카탈로그는 data/library.db.before-restore-*.bak 로 자동 저장된다."""
    manifest = validate_catalog_zip(zip_path)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safety = db.DATA_DIR / f"library.db.before-restore-{stamp}.bak"
    try:
        dst = sqlite3.connect(str(safety))
        conn.backup(dst)
        dst.close()
    except Exception:
        pass
    tmp = db.DATA_DIR / f"restore-src-{stamp}.db"
    faces_new = db.DATA_DIR / "faces_new"
    src = None
    try:
        with zipfile.ZipFile(zip_path) as z:
            with open(tmp, "wb") as f:
                f.write(z.read("library.db"))
            if faces_new.exists():
                shutil.rmtree(faces_new, ignore_errors=True)
            faces_new.mkdir(parents=True, exist_ok=True)
            for name in z.namelist():
                if name.startswith("faces/") and name.endswith(".jpg"):
                    with open(faces_new / Path(name).name, "wb") as f:
                        f.write(z.read(name))
        src = sqlite3.connect(str(tmp))
        src.backup(conn)        # 백업 DB → 현재 연결로 페이지 복사 (WAL 포함 일관 적용)
        src.close()
        src = None
        conn.commit()
    finally:
        if src is not None:
            try:
                src.close()
            except Exception:
                pass
        tmp.unlink(missing_ok=True)
    faces_dir = db.DATA_DIR / "faces"
    shutil.rmtree(faces_dir, ignore_errors=True)
    os.replace(faces_new, faces_dir)
    # 썸네일은 비운다 (복구된 DB와 썸네일 캐시 불일치 방지 — 필요할 때 다시 생성)
    shutil.rmtree(db.THUMB_DIR, ignore_errors=True)
    return manifest


# ====================================================================== 원본 사진 백업/복구 워커
class OriginalsWorker(QThread):
    progress = Signal(int, int, str)   # done, total, name
    finished_job = Signal(dict)
    failed = Signal(str)

    def __init__(self, mode: str, backup_root: str, target_root: str | None = None, parent=None):
        super().__init__(parent)
        self.mode = mode                # 'backup' | 'restore'
        self.backup_root = Path(backup_root)
        self.target_root = Path(target_root) if target_root else None
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            if self.mode == "backup":
                self._run_backup()
            else:
                self._run_restore()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))

    def _run_backup(self):
        conn = db.connect()
        rows = conn.execute(
            "SELECT p.id, p.path, p.rel, p.size, p.sha256, r.label root_label, r.id root_id, b.sha256 bsha "
            "FROM photos p JOIN roots r ON r.id=p.root_id LEFT JOIN backup_files b ON b.photo_id=p.id "
            "WHERE p.missing=0 ORDER BY p.id"
        ).fetchall()
        total = len(rows)
        copied = skipped = errors = 0
        nbytes = 0
        t0 = time.time()
        pending = 0
        self.progress.emit(0, total, "백업 준비 중...")
        for n, r in enumerate(rows, 1):
            if self._stop:
                break
            folder = f"{r['root_id']}_{_safe(r['root_label'] or 'root')}"
            dest = self.backup_root / folder / (r["rel"] or r["path"].split("\\")[-1])
            src = Path(r["path"])
            tmp = None
            try:
                if not src.exists():
                    errors += 1
                    continue
                size = r["size"] or src.stat().st_size
                if dest.exists() and dest.stat().st_size == size and r["bsha"]:
                    skipped += 1
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                tmp = dest.with_name(dest.name + ".part")
                sha = _sha256_with_copy(str(src), tmp)
                os.replace(tmp, dest)
                conn.execute(
                    "INSERT OR REPLACE INTO backup_files(photo_id, root_label, rel, sha256, size, backed_up_at) VALUES(?,?,?,?,?,?)",
                    (r["id"], folder, r["rel"], sha, size, int(time.time())))
                copied += 1
                nbytes += size
                pending += 1
                if pending >= 20:
                    conn.commit()
                    pending = 0
            except Exception:
                errors += 1
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except Exception:
                        pass
            if n % 4 == 0 or n == total:
                self.progress.emit(n, total, src.name)
        conn.commit()
        self.finished_job.emit({"mode": "backup", "total": total, "copied": copied, "skipped": skipped,
                                "errors": errors, "bytes": nbytes, "seconds": round(time.time() - t0, 1),
                                "stopped": self._stop})

    def _run_restore(self):
        conn = db.connect()
        rows = conn.execute(
            "SELECT root_label, rel, sha256, size FROM backup_files ORDER BY photo_id"
        ).fetchall()
        total = len(rows)
        copied = skipped = errors = 0
        nbytes = 0
        t0 = time.time()
        target = self.target_root
        if target is None:
            self.failed.emit("복구 대상 폴더가 지정되지 않았습니다.")
            return
        self.progress.emit(0, total, "복구 준비 중...")
        for n, r in enumerate(rows, 1):
            if self._stop:
                break
            src = self.backup_root / (r["root_label"] or "root") / (r["rel"] or "")
            dst = target / (r["root_label"] or "root") / (r["rel"] or "")
            name = Path(r["rel"] or "").name
            tmp = None
            try:
                if not src.exists():
                    errors += 1
                    continue
                if dst.exists() and dst.stat().st_size == src.stat().st_size:
                    skipped += 1
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(dst.name + ".part")
                sha = _sha256_with_copy(str(src), tmp)
                if r["sha256"] and sha != r["sha256"]:
                    tmp.unlink(missing_ok=True)
                    errors += 1
                    continue
                os.replace(tmp, dst)
                copied += 1
                nbytes += dst.stat().st_size
            except Exception:
                errors += 1
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except Exception:
                        pass
            if n % 4 == 0 or n == total:
                self.progress.emit(n, total, name)
        self.finished_job.emit({"mode": "restore", "total": total, "copied": copied, "skipped": skipped,
                                "errors": errors, "bytes": nbytes, "seconds": round(time.time() - t0, 1),
                                "stopped": self._stop})
