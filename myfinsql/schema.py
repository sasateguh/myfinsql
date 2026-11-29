"""Schema documentation for models and people, in English and Malay.

English text comes from the publisher's metadata (data/snapshot/meta/<id>.json).
Malay text comes from config/schema_ms.json: translations keyed by the English sentence
(column descriptions), by English label (code values) and by table (title, description,
methodology). Notes and glossary stay in English in both versions.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

import duckdb

from . import paths
from .snapshot import load_manifest

FREQ_MS = {"DAILY": "harian", "MONTHLY": "bulanan", "QUARTERLY": "suku tahunan", "YEARLY": "tahunan",
           "BIWEEKLY": "dua kali sebulan", "EVENT": "mengikut peristiwa", "HALF_YEARLY": "separuh tahunan"}
SENTENCE_SPLIT = re.compile(r"(?<=[.;:])\s+(?=[A-Z`(])")


@lru_cache(maxsize=1)
def translations() -> dict:
    f = paths.CONFIG / "schema_ms.json"
    if not f.exists():
        return {"tables": {}, "sentences": {}, "labels": {}}
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


def split_sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_SPLIT.split((text or "").strip()) if s]


def _meta(table_id: str) -> dict:
    with open(paths.SNAPSHOT_META / f"{table_id}.json", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=64)
def _columns(table_id: str) -> tuple:
    f = paths.SNAPSHOT / f"{table_id}.parquet"
    con = duckdb.connect()
    return tuple((r[0], r[1]) for r in con.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(f)]).fetchall())


def _tr_text(text: str, lang: str, missing: set | None = None) -> str:
    if lang == "en" or not text:
        return text or ""
    out = []
    for s in split_sentences(text):
        ms = translations()["sentences"].get(s)
        if ms is None:
            if missing is not None:
                missing.add(s)
            ms = s
        out.append(ms)
    return " ".join(out)


def _tr_label(label: str, lang: str, missing: set | None = None) -> str:
    if lang == "en":
        return label
    ms = translations()["labels"].get(label)
    if ms is None:
        if missing is not None:
            missing.add(label)
        return label
    return ms


def table_doc(table_id: str, lang: str = "en", missing: set | None = None) -> dict:
    meta = _meta(table_id)
    entry = next(e for e in load_manifest()["datasets"] if e["id"] == table_id)
    fields = {f["name"]: f for f in meta["fields"]}
    generic = fields.get("<currency_code>")
    t_ms = translations()["tables"].get(table_id, {})
    if lang == "ms":
        title = t_ms.get("title") or meta["title"]
        desc = t_ms.get("description") or meta["description"]
        method = t_ms.get("methodology") or meta.get("methodology") or ""
        for k in ("title", "description", "methodology"):
            if missing is not None and k not in t_ms and (k != "methodology" or meta.get("methodology")):
                missing.add(f"{table_id}.{k}")
    else:
        title, desc, method = meta["title"], meta["description"], meta.get("methodology") or ""
    cols, grouped = [], []
    for name, typ in _columns(table_id):
        f = fields.get(name)
        if f is None and generic is not None:
            grouped.append(name)
            continue
        values = {k: _tr_label(v, lang, missing) for k, v in (f or {}).get("values", {}).items()}
        cols.append({"name": name, "type": typ,
                     "description": _tr_text((f or {}).get("description", ""), lang, missing),
                     "values": values})
    if grouped:
        cols.append({"name": ", ".join(grouped), "type": "DOUBLE", "group": grouped,
                     "description": _tr_text(generic["description"], lang, missing), "values": {}})
    freq = meta.get("frequency", "")
    return {
        "id": table_id, "title": title, "description": desc, "methodology": method,
        "frequency": FREQ_MS.get(freq, freq.lower()) if lang == "ms" else freq.lower(),
        "rows": entry["rows"], "columns": cols,
        "notes": meta.get("notes") or "",
    }


def render(table_id: str, lang: str = "en", with_notes: bool = False) -> str:
    d = table_doc(table_id, lang)
    lab = {"en": ("Table", "rows", "Frequency", "Description", "Methodology", "Columns", "Values", "Notes"),
           "ms": ("Jadual", "baris", "Kekerapan", "Keterangan", "Metodologi", "Lajur", "Nilai", "Nota (bahasa Inggeris asal)")}[lang]
    lines = [f"{lab[0]}: {d['id']} ({d['rows']:,} {lab[1]})", f"{d['title']}. {lab[2]}: {d['frequency']}.",
             f"{lab[3]}: {d['description']}"]
    if d["methodology"]:
        lines.append(f"{lab[4]}: {' '.join(d['methodology'].split())}")
    lines.append(f"{lab[5]}:")
    for c in d["columns"]:
        line = f"- {c['name']} ({c['type']}): {c['description']}"
        if c["values"]:
            line += f" {lab[6]}: " + "; ".join(f"{k} = {v}" for k, v in c["values"].items()) + "."
        lines.append(line)
    if with_notes and d["notes"]:
        lines.append(f"{lab[7]}: {' '.join(d['notes'].split())}")
    return "\n".join(lines)


def prompt_block(table_ids: list[str], lang: str = "en") -> str:
    return "\n\n".join(render(t, lang) for t in table_ids)


def missing_translations() -> list[str]:
    missing: set = set()
    for e in load_manifest()["datasets"]:
        table_doc(e["id"], "ms", missing)
    return sorted(missing)


def write_docs() -> dict:
    """Write data/schema/schema.json and SCHEMA.en.md / SCHEMA.ms.md."""
    paths.SCHEMA.mkdir(parents=True, exist_ok=True)
    ids = [e["id"] for e in load_manifest()["datasets"]]
    out = {"tables": {t: {"en": table_doc(t, "en"), "ms": table_doc(t, "ms")} for t in ids},
           "note_ms": "Malay text translated by Claude (Anthropic) agent sessions; not yet reviewed by native speakers. Notes stay in English."}
    with open(paths.SCHEMA / "schema.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    heads = {
        "en": "# MyFinSQL schema (English)\n\nOne section per table, as given to models in the oracle-table setting "
              "(notes are shown here but not in prompts). Text from the publisher's metadata. "
              "Source: Bank Negara Malaysia (data.bnm.gov.my).\n",
        "ms": "# Skema MyFinSQL (Bahasa Melayu)\n\nSatu bahagian bagi setiap jadual. Teks Bahasa Melayu "
              "diterjemah oleh sesi ejen Claude (Anthropic) dan belum disemak oleh penutur asli; nota kekal dalam bahasa Inggeris asal. "
              "Sumber: Bank Negara Malaysia (data.bnm.gov.my).\n",
    }
    for lang in ("en", "ms"):
        body = "\n\n".join(f"## {t}\n\n```text\n{render(t, lang, with_notes=True)}\n```" for t in ids)
        (paths.SCHEMA / f"SCHEMA.{lang}.md").write_text(heads[lang] + "\n" + body + "\n", encoding="utf-8")
    return {"tables": len(ids), "missing_ms": len(missing_translations())}
