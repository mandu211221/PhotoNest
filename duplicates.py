"""PhotoNest - 중복 사진 탐지 (완전 중복 + 지각 해시 유사 중복) 및 격리 이동"""
from __future__ import annotations

import json
import os
import shutil
import time
from collections import defaultdict
from pathlib import Path

import db
import media

BAND_BITS = 16
BAND_COUNT = 4
MAX_BUCKET = 400  # 극단적으로 큰 버킷(단색 이미지 등)은 비교 생략


class UnionFind:
    def __init__(self):
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        p = self.parent
        if x not in p:
            p[x] = x
            return x
        root = x
        while p[root] != root:
            root = p[root]
        while p[x] != root:
            p[x], x = root, p[x]
        return root

    def union(self, a: int, b: int):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _sha256_for(conn, pid: int, path: str, cache: dict) -> str | None:
    if pid in cache:
        return cache[pid]
    row = conn.execute("SELECT sha256 FROM photos WHERE id=?", (pid,)).fetchone()
    if row and row["sha256"]:
        cache[pid] = row["sha256"]
        return cache[pid]
    try:
        h = media.full_sha256(path)
    except Exception:
        return None
    cache[pid] = h
    conn.execute("UPDATE photos SET sha256=? WHERE id=?", (h, pid))
    return h


def find_duplicate_groups(conn, threshold: int = 6, progress_cb=None) -> list[dict]:
    """중복 그룹 목록 반환. 각 그룹: kind(exact|similar), ids, best, savings, items[...]"""
    if progress_cb:
        progress_cb("후보 불러오는 중...")
    rows = conn.execute(
        "SELECT id, name, path, size, taken_at, width, height, qhash, dhash, sha256, ext, camera, live_kind "
        "FROM photos WHERE missing=0 AND qhash IS NOT NULL"
    ).fetchall()
    info = {r["id"]: dict(r) for r in rows}
    uf = UnionFind()
    exact_ids: set[int] = set()
    sha_cache: dict[int, str] = {}

    # 1) 완전 중복: qhash 로 1차 후보 → SHA-256 검증
    by_q = defaultdict(list)
    for r in rows:
        by_q[r["qhash"]].append(r["id"])
    groups_q = [ids for ids in by_q.values() if len(ids) > 1]
    if progress_cb:
        progress_cb(f"완전 중복 검증 중... ({len(groups_q)}개 후보군)")
    for ids in groups_q:
        by_sha = defaultdict(list)
        for pid in ids:
            if info[pid]["size"] is not None:
                h = _sha256_for(conn, pid, info[pid]["path"], sha_cache)
                if h:
                    by_sha[h].append(pid)
        for same in by_sha.values():
            if len(same) > 1:
                first = same[0]
                for pid in same[1:]:
                    uf.union(first, pid)
                exact_ids.update(same)
    conn.commit()

    # 2) 유사 중복: 64bit dHash 를 4개 밴드로 나눠 후보 비교 (해밍 거리 <= threshold)
    hashed = [(r["id"], r["dhash"] & 0xFFFFFFFFFFFFFFFF) for r in rows if r["dhash"] is not None]
    if threshold > 0 and len(hashed) > 1:
        if progress_cb:
            progress_cb(f"유사 중복 비교 중... ({len(hashed):,}장)")
        buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
        for pid, h in hashed:
            for b in range(BAND_COUNT):
                key = (b, (h >> (BAND_BITS * b)) & 0xFFFF)
                buckets[key].append(pid)
        dmap = dict(hashed)
        compared: set[tuple[int, int]] = set()
        for ids in buckets.values():
            n = len(ids)
            if n < 2 or n > MAX_BUCKET:
                continue
            for i in range(n):
                a = ids[i]
                ha = dmap[a]
                for j in range(i + 1, n):
                    b = ids[j]
                    pair = (a, b) if a < b else (b, a)
                    if pair in compared:
                        continue
                    compared.add(pair)
                    if uf.find(a) == uf.find(b):
                        continue
                    if _hamming(ha, dmap[b]) <= threshold:
                        uf.union(a, b)
        if progress_cb:
            progress_cb("그룹 정리 중...")

    # 3) 그룹 구성
    comps = defaultdict(list)
    for pid in info:
        comps[uf.find(pid)].append(pid)

    result = []
    for ids in comps.values():
        if len(ids) < 2:
            continue
        items = [info[i] for i in ids]
        # 대표 추천: 해상도 우선, 그다음 파일 크기 (원본일 확률이 높음)
        items.sort(key=lambda x: ((x["width"] or 0) * (x["height"] or 0), x["size"] or 0), reverse=True)
        best = items[0]["id"]
        savings = sum((x["size"] or 0) for x in items[1:])
        is_exact = all(x["id"] in exact_ids for x in items)
        if is_exact:
            # qhash/sha256 까지 같은 진짜 완전 중복인지 확인
            shas = {sha_cache.get(x["id"]) or x["sha256"] for x in items}
            is_exact = len(shas) == 1 and None not in shas
        result.append({
            "kind": "exact" if is_exact else "similar",
            "ids": [x["id"] for x in items],
            "best": best,
            "items": items,
            "savings": savings,
            "size": sum((x["size"] or 0) for x in items),
            "live": any(x["live_kind"] for x in items),
        })
    result.sort(key=lambda g: (-g["savings"], -len(g["ids"])))
    return result


def quarantine_photos(conn, photo_ids: list[int], progress_cb=None) -> dict:
    """선택한 사진을 휴지통(격리 폴더)으로 이동. 원본 삭제 아님 — 복원 가능."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest_root = db.QUARANTINE_DIR / stamp
    dest_root.mkdir(parents=True, exist_ok=True)
    manifest = []
    moved = failed = 0
    total = len(photo_ids)
    for n, pid in enumerate(photo_ids, 1):
        row = conn.execute("SELECT id, path, name, size, sha256 FROM photos WHERE id=?", (pid,)).fetchone()
        if not row:
            continue
        src = Path(row["path"])
        if not src.exists():
            # 이미 없는 파일이면 DB에서만 제거
            conn.execute("DELETE FROM photo_tags WHERE photo_id=?", (pid,))
            conn.execute("DELETE FROM photos WHERE id=?", (pid,))
            failed += 1
            continue
        # 원본 경로 구조를 유지해서 복원을 쉽게
        rel = Path(row["path"].replace(":", "").lstrip("\\/"))
        dest = dest_root / rel
        if dest.exists():
            dest = dest.with_name(f"{dest.stem}_{pid}{dest.suffix}")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))
            manifest.append({"id": pid, "from": row["path"], "to": str(dest), "name": row["name"], "size": row["size"]})
            for q in ("DELETE FROM photo_tags WHERE photo_id=?", "DELETE FROM faces WHERE photo_id=?",
                      "DELETE FROM animals WHERE photo_id=?", "DELETE FROM ai_done WHERE photo_id=?",
                      "DELETE FROM backup_files WHERE photo_id=?", "DELETE FROM photos WHERE id=?"):
                conn.execute(q, (pid,))
            moved += 1
        except Exception as e:  # noqa: BLE001
            manifest.append({"id": pid, "from": row["path"], "error": str(e)})
            failed += 1
        if progress_cb and (n % 5 == 0 or n == total):
            progress_cb(n, total)
    (dest_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    conn.commit()
    return {"moved": moved, "failed": failed, "dest": str(dest_root)}
