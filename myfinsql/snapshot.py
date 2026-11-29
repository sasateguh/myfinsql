"""Build data/snapshot/ from the vintaj archive of data.bnm.gov.my.

For each dataset in config/snapshot.toml the FIRST successful capture in the archive's
index (catatan/fail.jsonl) is taken. That pins the snapshot to the baseline vintage even
though the archive keeps adding newer versions. Files are copied byte for byte.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
from pathlib import Path

import duckdb

from . import paths


def _archive() -> Path:
    cfg = paths.load_toml("snapshot")
    return Path(os.path.expanduser(os.environ.get("MYFINSQL_ARCHIVE", cfg["archive"])))


def _first_records(index: Path, want_key: str) -> dict[str, dict]:
    """First record per dataset id in an append-only JSONL index."""
    first: dict[str, dict] = {}
    with open(index, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get("id") in first:
                continue
            if want_key == "sha256" and not (rec.get("status") == 200 and rec.get("sha256")):
                continue
            if want_key == "sha_definisi" and not rec.get("sha_definisi"):
                continue
            first[rec["id"]] = rec
    return first


def _latest_catalogue(archive: Path) -> dict[str, dict]:
    files = sorted((archive / "katalog").glob("*.json.gz"))
    rows = json.load(gzip.open(files[-1]))
    return {r["id"]: r for r in rows}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def build() -> dict:
    cfg = paths.load_toml("snapshot")
    archive = _archive()
    files = _first_records(archive / "catatan" / "fail.jsonl", "sha256")
    metas = _first_records(archive / "catatan" / "meta.jsonl", "sha_definisi")
    catalogue = _latest_catalogue(archive)
    paths.SNAPSHOT.mkdir(parents=True, exist_ok=True)
    paths.SNAPSHOT_META.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    entries = []
    for ds_id, theme in cfg["datasets"].items():
        rec = files[ds_id]
        sha = rec["sha256"]
        src = archive / "objek" / sha[:2] / f"{sha}.parquet"
        dst = paths.SNAPSHOT / f"{ds_id}.parquet"
        shutil.copyfile(src, dst)
        if _sha256(dst) != sha:
            raise RuntimeError(f"{ds_id}: copied file does not match archived SHA-256")
        meta_rec = metas[ds_id]
        meta = json.load(gzip.open(archive / "meta" / ds_id / f"{meta_rec['sha_definisi']}.json.gz"))
        with open(paths.SNAPSHOT_META / f"{ds_id}.json", "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        n_rows = con.execute("SELECT count(*) FROM read_parquet(?)", [str(dst)]).fetchone()[0]
        n_cols = len(con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(dst)]).fetchall())
        cat = catalogue.get(ds_id, {})
        entries.append({
            "id": ds_id,
            "theme": theme,
            "title": meta.get("title"),
            "frequency": meta.get("frequency"),
            "category": cat.get("kategori"),
            "section": cat.get("seksyen"),
            "first_obs": cat.get("obs_awal"),
            "last_obs": cat.get("obs_akhir"),
            "rows": n_rows,
            "cols": n_cols,
            "bytes": dst.stat().st_size,
            "sha256": sha,
            "captured_at": rec["masa"],
            "http_last_modified": rec.get("last_modified"),
            "definition_sha256": meta_rec["sha_definisi"],
            "source_url": cfg["source_url"].format(id=ds_id),
        })
    total = sum(e["bytes"] for e in entries)
    if total > cfg["max_total_mb"] * 1024 * 1024:
        raise RuntimeError(f"snapshot is {total} bytes, over max_total_mb")
    manifest = {
        "name": "MyFinSQL snapshot",
        "source": "Source: Bank Negara Malaysia (data.bnm.gov.my)",
        "terms": "Data and information are subject to Terms of Use for BNM Datasets",
        "terms_url": cfg["terms_url"],
        "vintage": cfg["vintage"],
        "tables": len(entries),
        "total_bytes": total,
        "datasets": entries,
    }
    with open(paths.SNAPSHOT / "manifest.json", "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return manifest


def load_manifest() -> dict:
    with open(paths.SNAPSHOT / "manifest.json", encoding="utf-8") as fh:
        return json.load(fh)


def verify() -> list[str]:
    """Return a list of problems (empty when every file matches its recorded SHA-256)."""
    problems = []
    for e in load_manifest()["datasets"]:
        f = paths.SNAPSHOT / f"{e['id']}.parquet"
        if not f.exists():
            problems.append(f"{e['id']}: missing")
        elif _sha256(f) != e["sha256"]:
            problems.append(f"{e['id']}: SHA-256 differs from manifest")
    return problems
