"""Optional Zerodha Kite Connect adapter for intraday / deep-history backfills.

``kiteconnect`` is *not* a hard dependency of ``stratminer``. It is imported
lazily inside the functions that actually talk to Zerodha, so the rest of the
platform imports and runs without the package installed.

The adapter enforces two things the Kite Connect API documents, and which are
easy to get wrong:

* per-interval maximum lookback windows (``_CHUNK_DAYS``), and
* a request rate no higher than three per second.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

__all__ = [
    "CHUNK_DAYS",
    "DEFAULT_INTERVAL",
    "KITE_API_KEY_ENV",
    "KITE_ACCESS_TOKEN_ENV",
    "MAX_REQUESTS_PER_SECOND",
    "compute_date_chunks",
    "download_equity_backfill",
    "fetch_instrument_history",
    "get_kite_client",
    "is_kite_configured",
]

KITE_API_KEY_ENV = "KITE_API_KEY"
KITE_ACCESS_TOKEN_ENV = "KITE_ACCESS_TOKEN"

DEFAULT_INTERVAL = "day"

#: Kite Connect's documented maximum lookback (in calendar days) per interval.
CHUNK_DAYS: dict[str, int] = {
    "day": 2000,
    "60minute": 400,
    "30minute": 200,
    "15minute": 200,
    "10minute": 100,
    "5minute": 100,
    "3minute": 100,
    "minute": 60,
}

MAX_REQUESTS_PER_SECOND = 3.0
_MIN_REQUEST_INTERVAL_SEC = 1.0 / MAX_REQUESTS_PER_SECOND

_HISTORY_COLUMNS: tuple[str, ...] = ("date", "open", "high", "low", "close", "volume")


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------


def is_kite_configured(
    environ: Mapping[str, str] | None = None,
) -> bool:
    """True when both ``KITE_API_KEY`` and ``KITE_ACCESS_TOKEN`` are present."""
    env = environ if environ is not None else os.environ
    return bool(env.get(KITE_API_KEY_ENV, "").strip()) and bool(
        env.get(KITE_ACCESS_TOKEN_ENV, "").strip()
    )


def get_kite_client(
    api_key: str | None = None,
    access_token: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Any:
    """Build a logged-in ``KiteConnect`` client.

    Raises ``RuntimeError`` when credentials are missing and ``ImportError``
    when ``kiteconnect`` is not installed.
    """
    env = environ if environ is not None else os.environ
    key = (api_key or env.get(KITE_API_KEY_ENV, "")).strip()
    token = (access_token or env.get(KITE_ACCESS_TOKEN_ENV, "")).strip()
    if not key or not token:
        raise RuntimeError(
            "Kite Connect is not configured: set KITE_API_KEY and KITE_ACCESS_TOKEN "
            "(or pass api_key/access_token explicitly)."
        )
    try:  # pragma: no cover - depends on optional dependency
        from kiteconnect import KiteConnect
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ImportError(
            "kiteconnect is not installed; run `uv sync --extra kite` "
            "or `pip install stratminer[kite]`."
        ) from exc
    kite = KiteConnect(api_key=key)
    kite.set_access_token(token)
    return kite


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------


def _validate_interval(interval: str) -> int:
    try:
        return CHUNK_DAYS[interval]
    except KeyError as exc:
        raise ValueError(
            f"unsupported Kite interval {interval!r}; expected one of {sorted(CHUNK_DAYS)}"
        ) from exc


def compute_date_chunks(
    start_date: date,
    end_date: date,
    interval: str = DEFAULT_INTERVAL,
) -> list[tuple[date, date]]:
    """Split an inclusive date range into Kite-safe request windows.

    Each chunk is inclusive of both endpoints and spans at most the documented
    lookback for ``interval``.
    """
    limit = _validate_interval(interval)
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")

    chunks: list[tuple[date, date]] = []
    cursor = start_date
    while cursor <= end_date:
        chunk_end = min(cursor + timedelta(days=limit - 1), end_date)
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks


# ---------------------------------------------------------------------------
# History fetching
# ---------------------------------------------------------------------------


def _empty_history(interval: str) -> pl.DataFrame:
    dtype = pl.Date if interval == "day" else pl.Datetime("us")
    return pl.DataFrame(
        {
            "date": pl.Series("date", [], dtype=dtype),
            "open": pl.Series("open", [], dtype=pl.Float64),
            "high": pl.Series("high", [], dtype=pl.Float64),
            "low": pl.Series("low", [], dtype=pl.Float64),
            "close": pl.Series("close", [], dtype=pl.Float64),
            "volume": pl.Series("volume", [], dtype=pl.Float64),
        }
    )


def _normalise_history(rows: list[dict[str, Any]], interval: str) -> pl.DataFrame:
    if not rows:
        return _empty_history(interval)
    frame = pl.DataFrame(rows)
    if "date" not in frame.columns:
        raise ValueError("Kite history rows are missing the 'date' key")
    if interval == "day":
        frame = frame.with_columns(pl.col("date").cast(pl.Date, strict=False))
    else:
        frame = frame.with_columns(pl.col("date").cast(pl.Datetime("us"), strict=False))
    for column in ("open", "high", "low", "close", "volume"):
        if column in frame.columns:
            frame = frame.with_columns(pl.col(column).cast(pl.Float64, strict=False))
        else:
            frame = frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(column))
    keep = [c for c in _HISTORY_COLUMNS if c in frame.columns]
    extra = [c for c in ("oi",) if c in frame.columns]
    frame = frame.select(keep + extra)
    return frame.unique(subset=["date"], keep="last").sort("date")


def fetch_instrument_history(
    kite_client: Any,
    instrument_token: int | str,
    start_date: date,
    end_date: date,
    interval: str = DEFAULT_INTERVAL,
    continuous: bool = False,
    *,
    sleeper: Callable[[float], None] | None = None,
) -> pl.DataFrame:
    """Fetch one instrument's history, chunked and rate limited.

    ``kite_client`` only needs a ``historical_data`` method, which keeps the
    function trivially testable with a fake.
    """
    sleep = sleeper or time.sleep
    chunks = compute_date_chunks(start_date, end_date, interval)
    if not chunks:
        return _empty_history(interval)

    rows: list[dict[str, Any]] = []
    for index, (chunk_start, chunk_end) in enumerate(chunks):
        if index:
            sleep(_MIN_REQUEST_INTERVAL_SEC)
        payload = kite_client.historical_data(
            instrument_token,
            chunk_start,
            chunk_end,
            interval,
            continuous=continuous,
        )
        if payload:
            rows.extend(payload)
    return _normalise_history(rows, interval)


# ---------------------------------------------------------------------------
# Bulk backfill
# ---------------------------------------------------------------------------


def _safe_symbol(symbol: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in symbol.strip())
    return cleaned or "UNKNOWN"


def download_equity_backfill(
    symbols_to_tokens: Mapping[str, int | str],
    start_date: date,
    end_date: date,
    out_dir: str | Path,
    interval: str = DEFAULT_INTERVAL,
    kite_client: Any | None = None,
    *,
    sleeper: Callable[[float], None] | None = None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Path]:
    """Download per-symbol history into ``out_dir/{interval}/{symbol}.parquet``.

    Returns a mapping of symbol to the written Parquet path. An empty history
    (no rows returned by Kite) is skipped rather than written as a zero-row
    file, so a resume run simply retries it.
    """
    _validate_interval(interval)
    if end_date < start_date:
        raise ValueError("end_date must be on or after start_date")
    if kite_client is None:
        kite_client = get_kite_client(environ=environ)

    target = Path(out_dir) / interval
    target.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for index, (symbol, token) in enumerate(symbols_to_tokens.items()):
        if index:
            (sleeper or time.sleep)(_MIN_REQUEST_INTERVAL_SEC)
        frame = fetch_instrument_history(
            kite_client,
            token,
            start_date,
            end_date,
            interval=interval,
            sleeper=sleeper,
        )
        if frame.is_empty():
            continue
        path = target / f"{_safe_symbol(symbol)}.parquet"
        frame.write_parquet(path)
        written[symbol] = path
    return written
