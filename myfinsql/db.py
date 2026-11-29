"""Sandboxed DuckDB over the snapshot.

Every table is loaded into an in-memory database, then external access (files, network,
extensions) is switched off and the configuration is locked. Only a single SELECT
statement is run per query, with a wall-clock limit.
"""
from __future__ import annotations

import datetime as dt
import decimal
import threading

import duckdb

from . import paths

_TABLES_CACHE: dict[str, object] = {}


class QueryError(Exception):
    """The query could not be run (refused, failed or timed out)."""


def table_ids() -> list[str]:
    from .snapshot import load_manifest

    return [e["id"] for e in load_manifest()["datasets"]]


def connect(tables: list[str] | None = None, threads: int = 2) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the snapshot tables loaded and external access disabled."""
    con = duckdb.connect(":memory:")
    con.execute(f"SET threads = {int(threads)}")
    con.execute("SET memory_limit = '1GB'")
    for t in tables or table_ids():
        f = paths.SNAPSHOT / f"{t}.parquet"
        con.execute(f'CREATE TABLE "{t}" AS SELECT * FROM read_parquet(?)', [str(f)])
    con.execute("SET enable_external_access = false")
    con.execute("SET autoinstall_known_extensions = false")
    con.execute("SET autoload_known_extensions = false")
    con.execute("SET lock_configuration = true")
    return con


def check_select(sql: str) -> str:
    """Accept exactly one SELECT statement (WITH ... SELECT counts). Return it stripped."""
    text = sql.strip().rstrip(";").strip()
    if not text:
        raise QueryError("empty query")
    try:
        stmts = duckdb.extract_statements(text)
    except duckdb.Error as exc:
        raise QueryError(f"parse error: {exc}") from exc
    if len(stmts) != 1:
        raise QueryError(f"expected one statement, got {len(stmts)}")
    if stmts[0].type != duckdb.StatementType.SELECT:
        raise QueryError(f"only SELECT is allowed, got {stmts[0].type.name}")
    return text


def _norm(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    return v


def run(con: duckdb.DuckDBPyConnection, sql: str, timeout_s: float = 20.0, max_rows: int = 1000):
    """Run one SELECT; return (columns, rows) with JSON-friendly values."""
    text = check_select(sql)
    cur = con.cursor()
    result: dict = {}

    def work():
        try:
            rel = cur.execute(text)
            cols = [d[0] for d in rel.description] if rel.description else []
            rows = rel.fetchmany(max_rows + 1)
            result["ok"] = (cols, rows)
        except Exception as exc:  # noqa: BLE001 - reported to caller as text
            result["err"] = exc

    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(timeout_s)
    if th.is_alive():
        cur.interrupt()
        th.join(5)
        raise QueryError(f"timed out after {timeout_s}s")
    if "err" in result:
        raise QueryError(f"{type(result['err']).__name__}: {result['err']}")
    cols, rows = result["ok"]
    if len(rows) > max_rows:
        raise QueryError(f"more than {max_rows} rows")
    return cols, [[_norm(v) for v in r] for r in rows]
