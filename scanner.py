"""PhotoNest - 라이브러리 스캐너 (증분·재개 가능, 10만 장 이상 대응)

네트워크(NAS/UNC) 폴더도 같은 방식으로 스캔한다. 접근할 수 없는 폴더는
오류로 기록하고, 그 폴더에 있던 기존 사진은 누락 처리하지 않는다.

속도: 파일별 stat과 메타데이터 읽기(해시·EXIF·dHash)는 워커 스레드 풀로
병렬화한다. 데이터베이스 쓰기는 스캐너 스레드에서만 수행하므로
동작·정지·오류 처리 방식은 순차 버전과 동일하다.
NAS처럼 지연이 큰 경로일수록 병렬화의 효과가 크다.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QThread, Signal

import db
import media
import netpaths

SKIP_DIRS = {
    "@eaDir", "#recycle", "@Recycle", "$RECYCLE.BIN", "System Volume Information",
    ".git", "__pycache__", ".Trashes", "lost+found", ".thumbnails", "node_modules",
}


def _worker_count() -> int:
    """파일 읽기(지연) 위주 작업이라 코어 수보다 넉넉히 주되, 무한정 늘리지는 않는다."""
    cpu = os.cpu_count() or 4
    return max(4, min(16, cpu * 2))


WORKERS = _worker_count()
STAT_BATCH = WORKERS * 64     # 열거 단계에서 한 번에 제출해 둘 stat 작업의 상한
META_CHUNK = WORKERS * 8      # 메타데이터 단계에서 한 번에 제출하는 작업 수


def _stat_file(rid: int, full: str, base: str):
    """워커: 파일 하나를 stat 한다. 읽을 수 없거나 빈 파일이면 None."""
    try:
        st = os.stat(full)
    except OSError:
        return None
    if st.st_size <= 0:
        return None
    return (rid, full, os.path.relpath(full, base), st.st_size, st.st_mtime_ns)


def _read_meta(full: str, sibling_names):
    """워커: 메타데이터(해시·EXIF·dHash·라이브 정보)를 읽는다. 예외는 호출측에서 처리."""
    st = os.stat(full)
    meta = media.read_metadata(full, st)
    pair = media.find_live_pair(full, sibling_names)
    if pair:
        meta["live_path"] = pair
        meta["live_kind"] = "paired"
        meta["live_len"] = None
    return meta


class Scanner(QThread):
    # (done, total, text) — total == 0 이면 준비/폴더 탐색처럼 진행률을 알 수 없는 단계
    progress = Signal(int, int, str)
    scan_changed = Signal()               # 배치 반영됨 (UI는 스로틀해서 새로고침)
    finished_scan = Signal(dict)
    failed = Signal(str)

    def __init__(self, root_ids: list[int] | None = None, parent=None):
        super().__init__(parent)
        self.root_ids = root_ids
        self._stop = False

    def stop(self):
        self._stop = True

    # ------------------------------------------------------------------ 수집
    def _enumerate(self, roots):
        """폴더를 돌며 사진 목록을 모으고, 폴더별 접근 결과(root_info)를 남긴다.

        os.walk 자체는 순차로 돌지만 파일별 stat 은 워커 풀로 병렬화한다
        (네트워크 폴더에서 파일 하나당 왕복 지연이 스캔 속도를 지배하기 때문).
        """
        files: list[tuple] = []
        dir_names: dict[str, list[str]] = {}
        root_info: dict[int, dict] = {}
        discovered = 0
        ex = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="scan-stat")
        try:
            for root in roots:
                rid = root["id"]
                base = root["path"]
                info = {
                    "id": rid, "path": base, "label": root["label"] or base,
                    "state": "connecting", "found": 0, "error": "",
                    "added": 0, "updated": 0, "unchanged": 0,
                }
                root_info[rid] = info
                if self._stop:
                    info["state"] = "stopped"
                    continue

                self.progress.emit(0, 0, f"연결 확인 중… {base}")
                # os.path.isdir 은 오류 원인을 삼키므로 scandir 로 직접 확인한다.
                try:
                    with os.scandir(base):
                        pass
                except OSError as e:
                    info["state"] = "error"
                    info["error"] = netpaths.friendly_path_error(base, e)
                    continue

                info["state"] = "scanning"
                found_root = 0
                walk_errors: list[OSError] = []
                last_emit = time.time()
                self.progress.emit(0, 0, f"폴더 찾는 중… {base}")
                pending = []

                def drain() -> None:
                    nonlocal discovered, found_root
                    for fut in pending:
                        r = fut.result()          # _stat_file 는 예외를 던지지 않는다
                        if r is not None:
                            files.append(r)
                            found_root += 1
                            discovered += 1
                    pending.clear()

                try:
                    for dirpath, dirnames, filenames in os.walk(base, onerror=walk_errors.append, followlinks=False):
                        if self._stop:
                            break
                        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
                        # 폴더 내 파일명 맵(라이브 포토 페어링용)
                        if len(filenames) <= 5000:
                            dir_names[dirpath] = filenames
                        for fn in filenames:
                            if fn.startswith("."):
                                continue
                            ext = os.path.splitext(fn)[1].lower()
                            if ext not in media.IMAGE_EXTS:
                                continue
                            full = os.path.join(dirpath, fn)
                            pending.append(ex.submit(_stat_file, rid, full, base))
                            if len(pending) >= STAT_BATCH:
                                drain()
                        now = time.time()
                        if now - last_emit >= 0.35:
                            last_emit = now
                            self.progress.emit(0, 0, f"폴더 찾는 중… {discovered:,}장 발견 · {base}")
                except OSError as e:  # os.walk 가 밖으로 던지는 경우는 드물지만 대비
                    walk_errors.append(e)
                finally:
                    drain()   # 남은 stat 작업 완료 (중지 요청이 있어도 제출된 작업은 회수)

                info["found"] = found_root
                if self._stop:
                    info["state"] = "stopped"
                elif walk_errors and found_root == 0:
                    info["state"] = "error"
                    info["error"] = netpaths.friendly_path_error(base, walk_errors[0])
                elif walk_errors:
                    info["state"] = "partial"
                    more = f" 외 {len(walk_errors) - 1}곳" if len(walk_errors) > 1 else ""
                    info["error"] = f"{netpaths.friendly_path_error(base, walk_errors[0])}{more}"
                elif found_root == 0:
                    info["state"] = "empty"
                else:
                    info["state"] = "ok"
                if info["state"] != "stopped":
                    self.progress.emit(0, 0, f"폴더 확인 완료 · {found_root:,}장 · {base}")
        finally:
            ex.shutdown(wait=True)

        return files, dir_names, root_info

    # ------------------------------------------------------------------ 실행
    def run(self):
        try:
            conn = db.connect()
            roots = db.list_roots(conn)
            if self.root_ids:
                roots = [r for r in roots if r["id"] in self.root_ids]
            if not roots:
                self.finished_scan.emit({
                    "added": 0, "updated": 0, "unchanged": 0, "missing": 0, "total": 0,
                    "seconds": 0.0, "stopped": self._stop, "errors": [], "failed_roots": 0, "roots": [],
                })
                return

            root_ids = [r["id"] for r in roots]
            qmarks = ",".join("?" for _ in root_ids)
            existing = {}
            for r in conn.execute(
                f"SELECT id, root_id, path, size, mtime_ns, missing FROM photos WHERE root_id IN ({qmarks})", root_ids
            ):
                existing[r["path"]] = (r["id"], r["size"], r["mtime_ns"], r["missing"], r["root_id"])

            t0 = time.time()
            files, dir_names, root_info = self._enumerate(roots)
            total = len(files)
            # 일부 하위 폴더를 못 읽은 폴더(partial)는 목록이 불완전하므로 누락 판정에서 뺀다.
            accessible = {
                rid for rid, info in root_info.items()
                if info["state"] in ("ok", "empty")
            }
            scanned_ok = {
                rid for rid, info in root_info.items()
                if info["state"] in ("ok", "empty", "partial")
            }
            self.progress.emit(0, total, "사진 정보를 확인하는 중…")

            seen_ids: set[int] = set()
            added = updated = unchanged = 0
            done = 0
            batch = 0

            # 1단계: 변경 없는 파일은 조회만 해 빠른다 (디스크 접근 없음)
            todo: list[tuple] = []
            for root_id, full, rel, size, mtime_ns in files:
                if self._stop:
                    break
                hit = existing.get(full)
                if hit and hit[1] == size and hit[2] == mtime_ns and not hit[3]:
                    seen_ids.add(hit[0])
                    unchanged += 1
                    root_info[root_id]["unchanged"] += 1
                    done += 1
                    if done % 200 == 0:
                        self.progress.emit(done, total, os.path.basename(full))
                else:
                    todo.append((root_id, full, rel, size, mtime_ns, hit))

            # 2단계: 나머지 파일의 메타데이터를 워커 풀로 병렬 읽는다.
            #        DB 쓰기는 이 스레드에서 순차적으로 수행한다 (기존 semantics 유지).
            if todo and not self._stop:
                ex = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="scan-meta")
                try:
                    i = 0
                    while i < len(todo) and not self._stop:
                        chunk = todo[i:i + META_CHUNK]
                        i += META_CHUNK
                        futs = []
                        for item in chunk:
                            root_id, full, _rel, _size, _mtime_ns, _hit = item
                            futs.append((ex.submit(_read_meta, full, dir_names.get(os.path.dirname(full))), item))
                        for fut, (root_id, full, rel, size, mtime_ns, hit) in futs:
                            if self._stop:
                                break
                            done += 1
                            name = os.path.basename(full)
                            try:
                                meta = fut.result()
                            except Exception:
                                if hit:
                                    seen_ids.add(hit[0])
                                    root_info[root_id]["unchanged"] += 1
                                continue

                            # dHash 는 부호 없는 64비트 → SQLite INTEGER(부호 있는 64비트) 범위로 변환
                            dh = meta.get("dhash")
                            if dh is not None and dh >= (1 << 63):
                                dh -= (1 << 64)
                            meta["dhash"] = dh
                            try:
                                if hit:
                                    conn.execute(
                                        """UPDATE photos SET root_id=?, rel=?, name=?, ext=?, size=?, mtime_ns=?,
                                           width=?, height=?, taken_at=?, taken_src=?, camera=?, lens=?, iso=?, fnum=?,
                                           exposure=?, focal=?, lat=?, lon=?, qhash=?, dhash=?, live_path=?, live_kind=?,
                                           live_len=?, sha256=NULL, missing=0 WHERE id=?""",
                                        (root_id, rel, name, media.ext_of(full), size, mtime_ns,
                                         meta["width"], meta["height"], meta["taken_at"], meta["taken_src"],
                                         meta["camera"], meta["lens"], meta["iso"], meta["fnum"], meta["exposure"],
                                         meta["focal"], meta["lat"], meta["lon"], meta["qhash"], meta["dhash"],
                                         meta["live_path"], meta["live_kind"], meta["live_len"], hit[0]),
                                    )
                                    seen_ids.add(hit[0])
                                    updated += 1
                                    root_info[root_id]["updated"] += 1
                                else:
                                    cur = conn.execute(
                                        """INSERT INTO photos(root_id, path, rel, name, ext, size, mtime_ns, width, height,
                                           taken_at, taken_src, camera, lens, iso, fnum, exposure, focal, lat, lon,
                                           qhash, dhash, live_path, live_kind, live_len, added_at)
                                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                        (root_id, full, rel, name, media.ext_of(full), size, mtime_ns, meta["width"], meta["height"],
                                         meta["taken_at"], meta["taken_src"], meta["camera"], meta["lens"], meta["iso"],
                                         meta["fnum"], meta["exposure"], meta["focal"], meta["lat"], meta["lon"],
                                         meta["qhash"], meta["dhash"], meta["live_path"], meta["live_kind"],
                                         meta["live_len"], int(time.time())),
                                    )
                                    seen_ids.add(cur.lastrowid)
                                    added += 1
                                    root_info[root_id]["added"] += 1
                            except Exception:
                                continue

                            batch += 1
                            if batch >= 80:
                                conn.commit()
                                batch = 0
                                self.scan_changed.emit()
                            if done % 20 == 0 or done == total:
                                self.progress.emit(done, total, name)
                finally:
                    ex.shutdown(wait=True)

            conn.commit()
            if batch:
                self.scan_changed.emit()

            # 사라진 파일 표시 — 이번에 정상적으로 읽은 폴더만 대상으로 한다.
            # (NAS가 꺼져 있거나 연결이 끊긴 폴더의 사진은 누락으로 바꾸지 않는다)
            missing = 0
            if not self._stop and accessible:
                gone_all = [
                    i for (i, _s, _m, _old, rid) in existing.values()
                    if i not in seen_ids and rid in accessible
                ]
                gone_new = [
                    i for (i, _s, _m, _old, rid) in existing.values()
                    if i not in seen_ids and rid in accessible and not _old
                ]
                for i in range(0, len(gone_all), 500):
                    chunk = gone_all[i:i + 500]
                    conn.executemany("UPDATE photos SET missing=1 WHERE id=?", [(x,) for x in chunk])
                missing = len(gone_new)
            if not self._stop and scanned_ok:
                acc_ids = sorted(scanned_ok)
                aq = ",".join("?" for _ in acc_ids)
                conn.execute(f"UPDATE roots SET last_scan=? WHERE id IN ({aq})", [int(time.time())] + acc_ids)
            conn.commit()

            # 폴더별 최종 상태 정리
            for info in root_info.values():
                if info["state"] in ("error", "stopped"):
                    continue
                if info["state"] in ("ok", "empty", "partial") and self._stop:
                    info["state"] = "stopped"

            errors = [info["error"] for info in root_info.values() if info["error"]]
            failed_roots = sum(1 for info in root_info.values() if info["state"] == "error")

            if self._stop:
                self.progress.emit(done, done, "중지됨")
            else:
                self.progress.emit(total, total, "완료")
            self.finished_scan.emit({
                "added": added, "updated": updated, "unchanged": unchanged,
                "missing": missing, "total": total, "seconds": round(time.time() - t0, 1),
                "stopped": self._stop, "errors": errors, "failed_roots": failed_roots,
                "roots": list(root_info.values()),
            })
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))
