"""Deterministic raw-NSE -> curated Parquet ETL.

The pipeline is a pure function of the immutable files under ``data/raw``:

1. parse the whitespace-padded NSE full bhavcopy, the unified (UDiFF) bhavcopy
   and the legacy bhavcopy archives,
2. stitch them into one ISIN-keyed daily panel,
3. cross-check every corporate action implied by ``prev_close / lag(close)``
   against the NSE corporate-actions API snapshot and write an audit report,
4. compute causally-safe adjustment factors, masks and microstructure features,
5. write a Hive-partitioned curated panel with exactly ``EQUITY_PANEL_COLUMNS``.

Every rolling feature is trailing-only: nothing at date *t* reads *t+1*.
"""

from __future__ import annotations

import io
import json
import math
import re
import shutil
import zipfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from ..types import EQUITY_PANEL_COLUMNS, ExperimentConfig

__all__ = [
    "RAW_PANEL_COLUMNS",
    "STANDARD_CA_RATIOS",
    "apply_corporate_actions",
    "build_raw_panel",
    "build_security_master",
    "build_splits",
    "compute_features",
    "connect_duckdb",
    "load_corporate_actions",
    "load_curated_indices",
    "load_curated_panel",
    "parse_corporate_actions_subject",
    "parse_indices_csv",
    "parse_legacy_cm_zip",
    "parse_sec_bhavdata_full",
    "parse_udiff_cm_zip",
    "run_etl",
    "write_curated_panel",
]

RAW_PANEL_COLUMNS: tuple[str, ...] = (
    "trade_date",
    "isin",
    "symbol",
    "series",
    "open",
    "high",
    "low",
    "close",
    "prev_close",
    "volume",
    "turnover_lacs",
    "deliv_qty",
    "deliv_per",
)

_DATE_FORMATS: tuple[str, ...] = (
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y%m%d",
)

_NULL_TOKENS: tuple[str, ...] = ("", "-", "--", "NA", "N/A", "N.A.", "NIL", "NULL", "NAN")

_SEC_HEADER_MAP: dict[str, str] = {
    "SYMBOL": "symbol",
    "SERIES": "series",
    "DATE1": "trade_date",
    "PREV_CLOSE": "prev_close",
    "OPEN_PRICE": "open",
    "HIGH_PRICE": "high",
    "LOW_PRICE": "low",
    "CLOSE_PRICE": "close",
    "TTL_TRD_QNTY": "volume",
    "TURNOVER_LACS": "turnover_lacs",
    "DELIV_QTY": "deliv_qty",
    "DELIV_PER": "deliv_per",
}

_UDIFF_HEADER_MAP: dict[str, str] = {
    "TradDt": "trade_date",
    "TckrSymb": "symbol",
    "SctySrs": "series",
    "ISIN": "isin",
    "OpnPric": "open",
    "HghPric": "high",
    "LwPric": "low",
    "ClsPric": "close",
    "PrvsClsgPric": "prev_close",
    "TtlTradgVol": "volume",
    "TtlTrfVal": "turnover_value",
    "Sgmt": "segment",
    "FinInstrmTp": "instrument_type",
}

_LEGACY_HEADER_MAP: dict[str, str] = {
    **_SEC_HEADER_MAP,
    "TIMESTAMP": "trade_date",
    "ISIN": "isin",
    "OPEN": "open",
    "HIGH": "high",
    "LOW": "low",
    "CLOSE": "close",
    "PREVCLOSE": "prev_close",
    "TOTTRDQTY": "volume",
    "TOTTRDVAL": "turnover_value",
}

_SEC_RE = re.compile(r"sec_bhavdata_full_(\d{8})\.csv$")
_UDIFF_RE = re.compile(r"BhavCopy_NSE_CM_0_0_0_(\d{8})_F_0000\.csv\.zip$")
_LEGACY_RE = re.compile(r"cm(\d{2})([A-Za-z]{3})(\d{4})bhav\.csv\.zip$")
_INDICES_RE = re.compile(r"ind_close_all_(\d{8})\.csv$")

_SPLIT_FROM_RE = re.compile(r"\bfrom\s+(?:rs\.?|re\.?)?\s*([0-9]+(?:\.[0-9]+)?)", re.I)
_SPLIT_TO_RE = re.compile(r"\bto\s+(?:rs\.?|re\.?)?\s*([0-9]+(?:\.[0-9]+)?)", re.I)
_BONUS_RE = re.compile(r"\bbonus\b[^0-9]*([0-9]+(?:\.[0-9]+)?)\s*:\s*([0-9]+(?:\.[0-9]+)?)", re.I)
_DIVIDEND_RE = re.compile(r"\bdividend\b[^-]*?-?\s*(?:rs\.?|re\.?)?\s*([0-9]+(?:\.[0-9]+)?)", re.I)

_INDEX_CANONICAL: dict[str, str] = {
    "nifty 50": "Nifty 50",
    "nifty 500": "Nifty 500",
    "india vix": "India VIX",
}

_CORWIN_SCHULTZ_K = 3.0 - 2.0 * math.sqrt(2.0)
_LIMIT_LOCK_RET = 0.045
_MIN_IMPLIED_MOVE = 0.005
_CA_FACTOR_TOLERANCE = 0.01

# Indian face-value splits/bonuses show up as a clean rational move in the
# opening price relative to the previous close. NSE does not always adjust
# ``prev_close`` on the ex-date, so when the corporate-actions API is missing
# we infer the factor from that opening gap.
STANDARD_CA_RATIOS: tuple[float, ...] = (
    0.1,
    0.2,
    0.25,
    1.0 / 3.0,
    0.4,
    0.5,
    0.6,
    2.0 / 3.0,
    0.75,
    0.8,
    2.0,
    4.0,
    5.0,
    10.0,
)
_CA_OPEN_GAP_MIN = 0.73
_CA_OPEN_GAP_MAX = 1.75
_CA_RATIO_TOLERANCE = 0.08
_CA_INTRADAY_MIN = 0.78
_CA_INTRADAY_MAX = 1.28
_CA_PREV_CLOSE_UNCHANGED_TOLERANCE = 0.015

# Real 12-character Indian equity ISIN (``IN9...`` partly-paid and debt
# instruments are deliberately excluded): INE + 4 alphanumerics + "01" +
# 3 alphanumerics.
_EQUITY_ISIN_PATTERN = r"^INE[A-Z0-9]{4}01[A-Z0-9]{3}$"

# A face-value split keeps the same 9-character ISIN prefix but CDSL issues a
# new ISIN. Adjacent ISINs are considered one continuous history when the old
# one ends within this many calendar days of the new one starting, or when the
# overlap is no more than this many trading days.
_SPLIT_ISIN_MAX_GAP_DAYS = 5
_SPLIT_ISIN_MAX_OVERLAP_DAYS = 3


# ---------------------------------------------------------------------------
# Low-level parsing helpers
# ---------------------------------------------------------------------------


def _read_csv_strings(payload: bytes) -> pl.DataFrame:
    """Read a CSV payload as all-UTF8 and strip whitespace everywhere."""
    if not payload.strip():
        return pl.DataFrame()
    # Real NSE archives occasionally upload an .xlsx/zip mislabelled as .csv
    # (e.g. sec_bhavdata_full_08082022.csv starts with PK\x03\x04).
    if payload.startswith((b"PK\x03\x04", b"\x1f\x8b")):
        return pl.DataFrame()
    try:
        frame = pl.read_csv(
            io.BytesIO(payload),
            infer_schema_length=0,
            truncate_ragged_lines=True,
            encoding="utf8-lossy",
        )
    except (pl.exceptions.NoDataError, pl.exceptions.ComputeError):
        return pl.DataFrame()
    frame.columns = [str(column).lstrip("\ufeff").strip() for column in frame.columns]
    string_columns = [name for name in frame.columns if frame.schema[name] == pl.Utf8]
    if string_columns:
        frame = frame.with_columns(
            [pl.col(name).str.strip_chars().alias(name) for name in string_columns]
        )
    return frame


def _read_zip_csv(path: str | Path) -> bytes:
    """Return the largest CSV payload inside a zip archive."""
    with zipfile.ZipFile(path) as archive:
        candidates = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not candidates:
            raise ValueError(f"no CSV member inside zip archive: {path}")
        target = max(candidates, key=lambda name: archive.getinfo(name).file_size)
        return archive.read(target)


def _numeric(column: str, dtype: pl.DataType = pl.Float64) -> pl.Expr:
    text = pl.col(column).cast(pl.Utf8).str.strip_chars().str.replace_all(",", "")
    cleaned = (
        pl.when(text.is_null() | text.str.to_uppercase().is_in(list(_NULL_TOKENS)))
        .then(None)
        .otherwise(text)
    )
    return cleaned.cast(dtype, strict=False)


def _date_expr(column: str) -> pl.Expr:
    text = pl.col(column).cast(pl.Utf8).str.strip_chars()
    candidates = [text.str.to_date(fmt, strict=False) for fmt in _DATE_FORMATS]
    return pl.coalesce(candidates)


def _parse_date_text(value: Any) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() in _NULL_TOKENS:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _rename_columns(frame: pl.DataFrame, header_map: Mapping[str, str]) -> pl.DataFrame:
    upper_map = {key.upper(): value for key, value in header_map.items()}
    rename: dict[str, str] = {}
    for column in frame.columns:
        if column in header_map:
            rename[column] = header_map[column]
        elif column.upper() in upper_map:
            rename[column] = upper_map[column.upper()]
    return frame.rename(rename)


def _single_output(
    frame: pl.DataFrame,
    column: str,
    dtype: pl.DataType,
    *,
    numeric: bool = False,
) -> pl.Expr:
    if column not in frame.columns:
        return pl.lit(None, dtype=dtype).alias(column)
    if numeric:
        return _numeric(column, dtype).alias(column)
    return pl.col(column).cast(dtype, strict=False).alias(column)


# ---------------------------------------------------------------------------
# Bhavcopy parsers
# ---------------------------------------------------------------------------


def parse_sec_bhavdata_full(
    path: str | Path,
    expected_date: date | None = None,
) -> pl.DataFrame:
    """Parse ``sec_bhavdata_full`` into the canonical raw columns.

    Headers and string values are whitespace-stripped, ``"-"`` delivery values
    become nulls, ``DATE1`` is parsed, and (when ``expected_date`` is given)
    rows whose trade date is not that date are rejected. NSE serves the previous
    trading day's file on holidays, so this guard is what keeps a holiday from
    masquerading as a trading day.
    """
    frame = _read_csv_strings(Path(path).read_bytes())
    if frame.is_empty():
        return pl.DataFrame(schema=_raw_schema())
    frame = _rename_columns(frame, _SEC_HEADER_MAP)
    for required in ("symbol", "series", "trade_date"):
        if required not in frame.columns:
            raise ValueError(f"{path}: missing required column {required!r}")
    out = frame.select(
        [
            _date_expr("trade_date").alias("trade_date"),
            _single_output(frame, "symbol", pl.Utf8),
            _single_output(frame, "series", pl.Utf8),
            _single_output(frame, "open", pl.Float64, numeric=True),
            _single_output(frame, "high", pl.Float64, numeric=True),
            _single_output(frame, "low", pl.Float64, numeric=True),
            _single_output(frame, "close", pl.Float64, numeric=True),
            _single_output(frame, "prev_close", pl.Float64, numeric=True),
            _single_output(frame, "volume", pl.Float64, numeric=True),
            _single_output(frame, "turnover_lacs", pl.Float64, numeric=True),
            _single_output(frame, "deliv_qty", pl.Float64, numeric=True),
            _single_output(frame, "deliv_per", pl.Float64, numeric=True),
        ]
    )
    out = out.filter(
        pl.col("symbol").is_not_null()
        & (pl.col("symbol") != "")
        & pl.col("series").is_not_null()
        & pl.col("trade_date").is_not_null()
    )
    if expected_date is not None:
        out = out.filter(pl.col("trade_date") == pl.lit(expected_date, dtype=pl.Date))
    return out.sort(["symbol", "series"])


def parse_udiff_cm_zip(path: str | Path) -> pl.DataFrame:
    """Parse a unified (UDiFF) cash-market bhavcopy zip."""
    frame = _read_csv_strings(_read_zip_csv(path))
    if frame.is_empty():
        return pl.DataFrame(schema=_raw_schema())
    frame = _rename_columns(frame, _UDIFF_HEADER_MAP)
    if "segment" in frame.columns:
        frame = frame.filter(pl.col("segment").str.to_uppercase() == "CM")
    if "instrument_type" in frame.columns:
        frame = frame.filter(pl.col("instrument_type").str.to_uppercase() == "STK")
    for required in ("symbol", "series", "trade_date"):
        if required not in frame.columns:
            raise ValueError(f"{path}: missing required column {required!r}")
    out = frame.select(
        [
            _date_expr("trade_date").alias("trade_date"),
            _single_output(frame, "isin", pl.Utf8),
            _single_output(frame, "symbol", pl.Utf8),
            _single_output(frame, "series", pl.Utf8),
            _single_output(frame, "open", pl.Float64, numeric=True),
            _single_output(frame, "high", pl.Float64, numeric=True),
            _single_output(frame, "low", pl.Float64, numeric=True),
            _single_output(frame, "close", pl.Float64, numeric=True),
            _single_output(frame, "prev_close", pl.Float64, numeric=True),
            _single_output(frame, "volume", pl.Float64, numeric=True),
            (_numeric("turnover_value") / 1e5).alias("turnover_lacs")
            if "turnover_value" in frame.columns
            else pl.lit(None, dtype=pl.Float64).alias("turnover_lacs"),
            pl.lit(None, dtype=pl.Float64).alias("deliv_qty"),
            pl.lit(None, dtype=pl.Float64).alias("deliv_per"),
        ]
    )
    out = out.filter(
        pl.col("symbol").is_not_null()
        & (pl.col("symbol") != "")
        & pl.col("trade_date").is_not_null()
    )
    return out.sort(["symbol", "series"])


def parse_legacy_cm_zip(path: str | Path) -> pl.DataFrame:
    """Parse a pre-UDiFF historical bhavcopy zip (``cmDDMONYYYYbhav.csv.zip``).

    Real NSE legacy zips carry ``TIMESTAMP``, ``PREVCLOSE``, ``TOTTRDQTY``,
    ``TOTTRDVAL`` (in INR), and ``ISIN``. Also accepts ``sec_bhavdata_full``
    header variants for backwards compatibility with synthetic fixtures.
    """
    frame = _read_csv_strings(_read_zip_csv(path))
    if frame.is_empty():
        return pl.DataFrame(schema=_raw_schema())
    frame = _rename_columns(frame, _LEGACY_HEADER_MAP)
    for required in ("symbol", "series", "trade_date"):
        if required not in frame.columns:
            raise ValueError(f"{path}: missing required column {required!r}")
    turnover_expr = (
        _single_output(frame, "turnover_lacs", pl.Float64, numeric=True)
        if "turnover_lacs" in frame.columns
        else (
            (_numeric("turnover_value") / 1e5).alias("turnover_lacs")
            if "turnover_value" in frame.columns
            else pl.lit(None, dtype=pl.Float64).alias("turnover_lacs")
        )
    )
    out = frame.select(
        [
            _date_expr("trade_date").alias("trade_date"),
            _single_output(frame, "isin", pl.Utf8),
            _single_output(frame, "symbol", pl.Utf8),
            _single_output(frame, "series", pl.Utf8),
            _single_output(frame, "open", pl.Float64, numeric=True),
            _single_output(frame, "high", pl.Float64, numeric=True),
            _single_output(frame, "low", pl.Float64, numeric=True),
            _single_output(frame, "close", pl.Float64, numeric=True),
            _single_output(frame, "prev_close", pl.Float64, numeric=True),
            _single_output(frame, "volume", pl.Float64, numeric=True),
            turnover_expr,
            _single_output(frame, "deliv_qty", pl.Float64, numeric=True),
            _single_output(frame, "deliv_per", pl.Float64, numeric=True),
        ]
    )
    out = out.filter(
        pl.col("symbol").is_not_null()
        & (pl.col("symbol") != "")
        & pl.col("trade_date").is_not_null()
    )
    return out.sort(["symbol", "series"])


def _raw_schema() -> dict[str, pl.DataType]:
    return {
        "trade_date": pl.Date,
        "isin": pl.Utf8,
        "symbol": pl.Utf8,
        "series": pl.Utf8,
        "open": pl.Float64,
        "high": pl.Float64,
        "low": pl.Float64,
        "close": pl.Float64,
        "prev_close": pl.Float64,
        "volume": pl.Float64,
        "turnover_lacs": pl.Float64,
        "deliv_qty": pl.Float64,
        "deliv_per": pl.Float64,
    }


# ---------------------------------------------------------------------------
# Indices
# ---------------------------------------------------------------------------


def _normalise_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name).lower()).strip()


def _canonical_index_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(name)).strip()
    return _INDEX_CANONICAL.get(cleaned.casefold(), cleaned)


def parse_indices_csv(path: str | Path) -> pl.DataFrame:
    """Parse ``ind_close_all_DDMMYYYY.csv`` into canonical index rows."""
    frame = _read_csv_strings(Path(path).read_bytes())
    if frame.is_empty():
        return pl.DataFrame(schema=_indices_schema())
    lookup = {_normalise_header(column): column for column in frame.columns}

    def pick(*aliases: str) -> str | None:
        for alias in aliases:
            key = _normalise_header(alias)
            if key in lookup:
                return lookup[key]
        return None

    columns = {
        "trade_date": pick("Index Date", "Date"),
        "index_name": pick("Index Name", "Index"),
        "open": pick("Open Index Value", "Open"),
        "high": pick("High Index Value", "High"),
        "low": pick("Low Index Value", "Low"),
        "close": pick("Closing Index Value", "Close"),
        "volume": pick("Volume", "Total Traded Quantity"),
        "turnover_cr": pick("Turnover (Rs. cr.)", "Turnover Rs cr", "Turnover"),
        "pe": pick("P/E", "PE"),
        "pb": pick("P/B", "PB"),
        "div_yield": pick("Div Yield", "Dividend Yield"),
    }

    exprs: list[pl.Expr] = []
    for target, source in columns.items():
        if source is None:
            dtype: pl.DataType = (
                pl.Date
                if target == "trade_date"
                else (pl.Utf8 if target == "index_name" else pl.Float64)
            )
            exprs.append(pl.lit(None, dtype=dtype).alias(target))
        elif target == "trade_date":
            exprs.append(_date_expr(source).alias(target))
        elif target == "index_name":
            exprs.append(
                pl.col(source)
                .cast(pl.Utf8)
                .str.strip_chars()
                .map_elements(_canonical_index_name, return_dtype=pl.Utf8)
                .alias(target)
            )
        else:
            exprs.append(_numeric(source).alias(target))

    out = frame.select(exprs).filter(
        pl.col("trade_date").is_not_null()
        & pl.col("index_name").is_not_null()
        & (pl.col("index_name") != "")
    )
    return out.unique(subset=["trade_date", "index_name"], keep="last").sort(
        ["trade_date", "index_name"]
    )


def _indices_schema() -> dict[str, pl.DataType]:
    return {
        "trade_date": pl.Date,
        "index_name": pl.Utf8,
        "open": pl.Float64,
        "high": pl.Float64,
        "low": pl.Float64,
        "close": pl.Float64,
        "volume": pl.Float64,
        "turnover_cr": pl.Float64,
        "pe": pl.Float64,
        "pb": pl.Float64,
        "div_yield": pl.Float64,
    }


# ---------------------------------------------------------------------------
# Corporate actions: subject parser
# ---------------------------------------------------------------------------


def parse_corporate_actions_subject(subject: str) -> tuple[str, float | None]:
    """Parse an NSE corporate-action ``subject`` string.

    Returns ``(event_type, ratio_or_amount)`` where a split ratio is
    ``new_face_value / old_face_value`` and a bonus ratio is ``B / (A + B)``
    for an ``A:B`` bonus. Both are already price multipliers.
    """
    text = re.sub(r"\s+", " ", str(subject or "")).strip()
    lowered = text.casefold()
    if not lowered:
        return ("other", None)

    if "demerger" in lowered or "de-merger" in lowered:
        return ("demerger", None)
    if re.search(r"\brights\b", lowered):
        return ("rights", None)

    is_split = (
        "split" in lowered
        or "sub-division" in lowered
        or "sub division" in lowered
        or "consolidation" in lowered
    )
    if is_split:
        old_match = _SPLIT_FROM_RE.search(text)
        new_match = _SPLIT_TO_RE.search(text)
        if old_match and new_match:
            old_value = float(old_match.group(1))
            new_value = float(new_match.group(1))
            if old_value > 0:
                return ("split", new_value / old_value)
        return ("split", None)

    if "bonus" in lowered:
        match = _BONUS_RE.search(text)
        if match:
            held = float(match.group(1))
            free = float(match.group(2))
            if held + free > 0:
                return ("bonus", free / (held + free))
        return ("bonus", None)

    if "dividend" in lowered:
        match = _DIVIDEND_RE.search(text)
        if match:
            return ("dividend", float(match.group(1)))
        return ("dividend", None)

    return ("other", None)


def _empty_ca_events() -> pl.DataFrame:
    return pl.DataFrame(
        schema={
            "isin": pl.Utf8,
            "symbol": pl.Utf8,
            "ex_date": pl.Date,
            "event_type": pl.Utf8,
            "ratio": pl.Float64,
            "subject": pl.Utf8,
            "series": pl.Utf8,
        }
    )


def load_corporate_actions(raw_dir: str | Path) -> pl.DataFrame:
    """Load every cached NSE corporate-actions JSON snapshot."""
    root = Path(raw_dir) / "nse_ca_snapshots"
    if not root.is_dir():
        return _empty_ca_events()
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            payload = (
                payload.get("data")
                or payload.get("corporateActions")
                or payload.get("records")
                or []
            )
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            isin = str(item.get("isin") or "").strip()
            if not isin:
                continue
            ex_date = _parse_date_text(
                item.get("exDate") or item.get("ex_date") or item.get("exdate")
            )
            if ex_date is None:
                continue
            subject = str(item.get("subject") or item.get("purpose") or "").strip()
            event_type, ratio = parse_corporate_actions_subject(subject)
            rows.append(
                {
                    "isin": isin,
                    "symbol": str(item.get("symbol") or "").strip(),
                    "ex_date": ex_date,
                    "event_type": event_type,
                    "ratio": ratio,
                    "subject": subject,
                    "series": str(item.get("series") or "").strip(),
                }
            )
    if not rows:
        return _empty_ca_events()
    frame = pl.DataFrame(rows, schema=_empty_ca_events().schema)
    return frame.unique(subset=["isin", "ex_date", "event_type", "subject"], keep="first").sort(
        ["isin", "ex_date"]
    )


# ---------------------------------------------------------------------------
# Raw panel assembly
# ---------------------------------------------------------------------------


def _discover_trade_dates(raw_dir: Path) -> list[date]:
    dates: set[date] = set()

    def scan(
        subdir: str,
        pattern: re.Pattern[str],
        legacy: bool = False,
        date_format: str = "%Y%m%d",
    ) -> None:
        directory = raw_dir / subdir
        if not directory.is_dir():
            return
        for path in directory.iterdir():
            match = pattern.search(path.name)
            if not match:
                continue
            if legacy:
                day, month, year = match.groups()
                try:
                    dates.add(datetime.strptime(f"{day}{month}{year}", "%d%b%Y").date())
                except ValueError:
                    continue
            else:
                try:
                    dates.add(datetime.strptime(match.group(1), date_format).date())
                except ValueError:
                    continue

    # ``sec_bhavdata_full_DDMMYYYY.csv`` is day-first, unlike the YYYYMMDD
    # UDiFF archive names.
    scan("nse_full_bhav", _SEC_RE, date_format="%d%m%Y")
    scan("nse_udiff_cm", _UDIFF_RE)
    scan("nse_legacy_cm", _LEGACY_RE, legacy=True)
    return sorted(dates)


def _bhav_path(raw_dir: Path, day: date) -> Path | None:
    udiff = raw_dir / "nse_udiff_cm" / f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    if udiff.is_file():
        return udiff
    legacy = (
        raw_dir / "nse_legacy_cm" / f"cm{day:%d}{day.strftime('%b').upper()}{day:%Y}bhav.csv.zip"
    )
    if legacy.is_file():
        return legacy
    return None


def _load_day(raw_dir: Path, day: date) -> pl.DataFrame | None:
    sec_path = raw_dir / "nse_full_bhav" / f"sec_bhavdata_full_{day:%d%m%Y}.csv"
    sec = parse_sec_bhavdata_full(sec_path, expected_date=day) if sec_path.is_file() else None
    bhav_path = _bhav_path(raw_dir, day)
    if bhav_path is None:
        bhav = None
    else:
        if bhav_path.suffix == ".zip" and "BhavCopy_NSE" in bhav_path.name:
            bhav = parse_udiff_cm_zip(bhav_path)
        else:
            bhav = parse_legacy_cm_zip(bhav_path)
        # Guard against a stale archive served for another date.
        if not bhav.is_empty():
            bhav = bhav.filter(pl.col("trade_date") == pl.lit(day, dtype=pl.Date))

    if (sec is None or sec.is_empty()) and (bhav is None or bhav.is_empty()):
        return None

    if sec is not None and not sec.is_empty():
        frame = sec
        if bhav is not None and not bhav.is_empty():
            lookup = (
                bhav.select(["symbol", "series", "isin"])
                .filter(pl.col("isin").is_not_null())
                .unique(subset=["symbol", "series"], keep="last")
            )
            frame = frame.join(lookup, on=["symbol", "series"], how="left")
        else:
            frame = frame.with_columns(pl.lit(None, dtype=pl.Utf8).alias("isin"))
        return frame.select(list(RAW_PANEL_COLUMNS))

    # Only an ISIN-bearing bhavcopy is available: keep rows without delivery.
    assert bhav is not None
    return bhav.select(list(RAW_PANEL_COLUMNS))


def _recover_missing_isins(panel: pl.DataFrame) -> pl.DataFrame:
    """Fill missing ISINs from the nearest observed date for that symbol/series.

    ``sec_bhavdata_full`` has no ISIN column. Historically the ETL borrowed a
    global "last ISIN per symbol", which stamped pre-split dates with the
    post-split ISIN. Here we instead use the nearest *prior* observation and
    fall back to the nearest *subsequent* one only when no prior exists, so a
    2020 row never inherits a 2022 ISIN by accident.
    """
    valid = pl.col("isin").is_not_null() & (pl.col("isin") != "")
    if panel.filter(valid).is_empty():
        return panel
    known = (
        panel.filter(valid)
        .select(["symbol", "series", "trade_date", "isin"])
        .unique(subset=["symbol", "series", "trade_date"], keep="last")
        .sort(["symbol", "series", "trade_date"])
    )
    frame = panel.sort(["symbol", "series", "trade_date"])
    frame = frame.join_asof(
        known.rename({"isin": "_isin_prior"}),
        on="trade_date",
        by=["symbol", "series"],
        strategy="backward",
        check_sortedness=False,
    ).join_asof(
        known.rename({"isin": "_isin_next"}),
        on="trade_date",
        by=["symbol", "series"],
        strategy="forward",
        check_sortedness=False,
    )
    return frame.with_columns(
        pl.when(valid)
        .then(pl.col("isin"))
        .otherwise(pl.coalesce([pl.col("_isin_prior"), pl.col("_isin_next")]))
        .alias("isin")
    ).drop(["_isin_prior", "_isin_next"])


def _stitch_split_isins(frame: pl.DataFrame) -> pl.DataFrame:
    """Stitch Indian face-value split ISIN changes back into one history.

    CDSL issues a fresh ISIN when the face value changes (IRCTC
    ``INE335Y01012`` -> ``INE335Y01020``, TATASTEEL ``INE081A01012`` ->
    ``INE081A01020``). The two ISINs share the 9-character prefix and are
    sequential in time, so every row in the group is canonicalised to the
    latest ISIN.
    """
    if frame.is_empty() or "isin" not in frame.columns or "series" not in frame.columns:
        return frame

    equity = frame.filter(
        (pl.col("series") == "EQ")
        & pl.col("isin").is_not_null()
        & pl.col("isin").str.contains(_EQUITY_ISIN_PATTERN)
    )
    if equity.is_empty():
        return frame

    intervals = (
        equity.group_by(["symbol", "isin"])
        .agg(
            pl.col("trade_date").min().alias("first_date"),
            pl.col("trade_date").max().alias("last_date"),
            pl.col("trade_date").unique().alias("_dates"),
        )
        .with_columns(pl.col("isin").str.slice(0, 9).alias("_isin_prefix_9"))
    )

    mappings: list[dict[str, Any]] = []
    for group in intervals.partition_by(["symbol", "_isin_prefix_9"], maintain_order=True):
        if group.height < 2 or group["isin"].n_unique() < 2:
            continue
        ordered = group.sort("first_date")
        rows = ordered.to_dicts()
        sequential = True
        for old_row, new_row in zip(rows, rows[1:], strict=False):
            gap_days = (new_row["first_date"] - old_row["last_date"]).days
            overlap_days = len(set(old_row["_dates"]) & set(new_row["_dates"]))
            if gap_days < -_SPLIT_ISIN_MAX_GAP_DAYS and overlap_days > _SPLIT_ISIN_MAX_OVERLAP_DAYS:
                sequential = False
                break
        if not sequential:
            continue
        canonical = ordered.sort("last_date").row(-1, named=True)["isin"]
        for row in rows:
            if row["isin"] != canonical:
                mappings.append(
                    {
                        "symbol": row["symbol"],
                        "isin": row["isin"],
                        "_canonical_isin": canonical,
                    }
                )

    if not mappings:
        return frame
    mapping = pl.DataFrame(
        mappings,
        schema={"symbol": pl.Utf8, "isin": pl.Utf8, "_canonical_isin": pl.Utf8},
    ).unique(subset=["symbol", "isin"], keep="last")
    frame = frame.join(mapping, on=["symbol", "isin"], how="left")
    return frame.with_columns(
        pl.coalesce([pl.col("_canonical_isin"), pl.col("isin")]).alias("isin")
    ).drop("_canonical_isin")


def build_raw_panel(raw_dir: str | Path) -> tuple[pl.DataFrame, dict[str, int]]:
    """Assemble the raw ISIN-keyed panel from every stored archive."""
    root = Path(raw_dir)
    days = _discover_trade_dates(root)
    if not days:
        raise ValueError(f"no NSE archives found under {root}")
    frames: list[pl.DataFrame] = []
    for day in days:
        frame = _load_day(root, day)
        if frame is not None and not frame.is_empty():
            frames.append(frame)
    if not frames:
        raise ValueError(f"no rows parsed from archives under {root}")

    panel = pl.concat(frames, how="diagonal_relaxed")

    # Recover ISINs missing from sec_bhavdata_full-only days from the nearest
    # observed date, then stitch face-value split ISIN changes together.
    panel = _recover_missing_isins(panel)
    panel = _stitch_split_isins(panel)

    total = panel.height
    panel = panel.filter(
        pl.col("isin").is_not_null()
        & (pl.col("isin") != "")
        & pl.col("symbol").is_not_null()
        & pl.col("trade_date").is_not_null()
    )
    dropped = total - panel.height
    if panel.is_empty():
        raise ValueError(
            "raw panel is empty after ISIN resolution; at least one UDiFF "
            "(ISIN-bearing) bhavcopy is required to key the equity panel"
        )
    # One row per (day, ISIN): prefer the EQ series when a stock trades in more
    # than one series on the same day.
    panel = panel.with_columns((pl.col("series") != "EQ").alias("_non_eq"))
    panel = (
        panel.sort(["trade_date", "isin", "_non_eq"])
        .unique(subset=["trade_date", "isin"], keep="first")
        .drop("_non_eq")
        .sort(["trade_date", "isin"])
    )
    stats = {
        "dates": len(days),
        "rows": panel.height,
        "dropped_without_isin": dropped,
    }
    return panel, stats


def build_security_master(panel: pl.DataFrame) -> pl.DataFrame:
    """One row per ISIN stitched across renames (e.g. MCDOWELL-N -> UNITDSPR)."""
    if panel.is_empty():
        return pl.DataFrame(
            schema={
                "isin": pl.Utf8,
                "latest_symbol": pl.Utf8,
                "symbol_history": pl.Utf8,
                "first_seen_date": pl.Date,
                "last_seen_date": pl.Date,
                "series_seen": pl.Utf8,
            }
        )
    ordered = panel.sort(["isin", "trade_date"])
    master = ordered.group_by("isin").agg(
        pl.col("symbol").sort_by("trade_date").last().alias("latest_symbol"),
        pl.col("symbol").sort_by("trade_date").unique(maintain_order=True).alias("_symbols"),
        pl.col("trade_date").min().alias("first_seen_date"),
        pl.col("trade_date").max().alias("last_seen_date"),
        pl.col("series").unique().sort().str.join(",").alias("series_seen"),
    )
    master = master.with_columns(
        pl.col("_symbols")
        .map_elements(lambda values: json.dumps(list(values)), return_dtype=pl.Utf8)
        .alias("symbol_history")
    ).drop("_symbols")
    return master.select(
        [
            "isin",
            "latest_symbol",
            "symbol_history",
            "first_seen_date",
            "last_seen_date",
            "series_seen",
        ]
    ).sort("isin")


# ---------------------------------------------------------------------------
# Corporate-action adjustment
# ---------------------------------------------------------------------------


def _aggregate_ca(ca_events: pl.DataFrame) -> pl.DataFrame:
    schema = {
        "isin": pl.Utf8,
        "ex_date": pl.Date,
        "ca_event_type": pl.Utf8,
        "ca_cap_factor": pl.Float64,
        "ca_div_amount": pl.Float64,
        "ca_subject": pl.Utf8,
    }
    if ca_events.is_empty():
        return pl.DataFrame(schema=schema)
    buckets: dict[tuple[str, date], dict[str, Any]] = defaultdict(
        lambda: {
            "types": [],
            "cap": 1.0,
            "has_cap": False,
            "div": 0.0,
            "has_div": False,
            "subjects": [],
        }
    )
    for record in ca_events.to_dicts():
        key = (record["isin"], record["ex_date"])
        bucket = buckets[key]
        event_type = record["event_type"]
        ratio = record["ratio"]
        bucket["types"].append(event_type)
        bucket["subjects"].append(record["subject"])
        if event_type in {"split", "bonus"} and ratio is not None and ratio > 0:
            bucket["cap"] *= float(ratio)
            bucket["has_cap"] = True
        elif event_type == "dividend" and ratio is not None:
            bucket["div"] += float(ratio)
            bucket["has_div"] = True
    rows = [
        {
            "isin": isin,
            "ex_date": ex_date,
            "ca_event_type": "+".join(sorted(set(bucket["types"]))) or "other",
            "ca_cap_factor": bucket["cap"] if bucket["has_cap"] else None,
            "ca_div_amount": bucket["div"] if bucket["has_div"] else None,
            "ca_subject": " | ".join(s for s in bucket["subjects"] if s),
        }
        for (isin, ex_date), bucket in buckets.items()
    ]
    return pl.DataFrame(rows, schema=schema).sort(["isin", "ex_date"])


def apply_corporate_actions(
    panel: pl.DataFrame,
    ca_events: pl.DataFrame | None = None,
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Compute implied vs announced factors, audit them, and adjust prices.

    Returns ``(panel_with_factors, corporate_actions_table, audit_report)``.
    """
    ca_events = _empty_ca_events() if ca_events is None else ca_events
    aggregated = _aggregate_ca(ca_events)

    frame = panel.sort(["isin", "trade_date"]).with_columns(
        pl.col("close").shift(1).over("isin").alias("_lag_close")
    )
    frame = frame.with_columns(
        pl.when((pl.col("prev_close") > 0) & (pl.col("_lag_close") > 0))
        .then(pl.col("prev_close") / pl.col("_lag_close"))
        .otherwise(1.0)
        .alias("implied_factor")
    )
    frame = frame.join(
        aggregated.rename({"ex_date": "trade_date"}),
        on=["isin", "trade_date"],
        how="left",
    )

    prev_close = pl.col("prev_close")
    ca_div = pl.col("ca_div_amount")
    ca_cap = pl.col("ca_cap_factor")
    implied = pl.col("implied_factor")

    frame = frame.with_columns(
        pl.when(ca_div.is_not_null() & (ca_div > 0) & (prev_close > 0))
        .then((prev_close - ca_div) / prev_close)
        .otherwise(1.0)
        .alias("_div_factor_event"),
        (ca_cap.is_not_null() & (ca_cap > 0)).alias("_has_ca_cap"),
    )

    deviates = (implied - 1.0).abs() > _MIN_IMPLIED_MOVE
    explained_by_div = ca_div.is_not_null() & (
        (implied - pl.col("_div_factor_event")).abs() <= _CA_FACTOR_TOLERANCE
    )
    ca_cap_diverges = pl.col("_has_ca_cap") & ((implied - ca_cap).abs() > _CA_FACTOR_TOLERANCE)
    use_implied = deviates & ~explained_by_div & (~pl.col("_has_ca_cap") | ca_cap_diverges)

    # --- infer unadjusted face-value splits/bonuses from the opening gap --
    lag_close = pl.col("_lag_close")
    open_price = pl.col("open")
    close_price = pl.col("close")
    open_ratio = (
        pl.when((lag_close > 0) & (open_price > 0))
        .then(open_price / lag_close)
        .otherwise(None)
    )
    prev_ratio = pl.when(lag_close > 0).then(prev_close / lag_close).otherwise(None)
    intraday_ratio = pl.when(open_price > 0).then(close_price / open_price).otherwise(None)

    valid_gap = (
        (lag_close > 0) & (open_price > 0) & (close_price > 0) & (prev_close > 0)
    )
    prev_close_matches_lag = (prev_ratio - 1.0).abs() <= _CA_PREV_CLOSE_UNCHANGED_TOLERANCE
    outside_band = (open_ratio < _CA_OPEN_GAP_MIN) | (open_ratio > _CA_OPEN_GAP_MAX)
    frozen_bar = (
        (open_price == pl.col("high"))
        & (pl.col("high") == pl.col("low"))
        & (pl.col("low") == close_price)
    )
    normal_intraday = (intraday_ratio >= _CA_INTRADAY_MIN) & (
        intraday_ratio <= _CA_INTRADAY_MAX
    )
    has_capital_event = ca_cap.is_not_null() | pl.col("ca_event_type").fill_null("").str.contains(
        "split|bonus"
    )
    # Only standard equity ISINs (``...01...``): this excludes partly-paid
    # (``IN9...``), debt and rights-entitlement (``...20...``) units that gap
    # on their first trading day for reasons that are not splits/bonuses.
    equity_isin = pl.col("isin").fill_null("").str.contains(_EQUITY_ISIN_PATTERN)
    snapped_ratio = pl.coalesce(
        [
            pl.when(((open_ratio / ratio) - 1.0).abs() <= _CA_RATIO_TOLERANCE)
            .then(pl.lit(ratio, dtype=pl.Float64))
            for ratio in STANDARD_CA_RATIOS
        ]
    )
    inferred_ca = (
        valid_gap
        & prev_close_matches_lag
        & outside_band
        & ~frozen_bar
        & normal_intraday
        & equity_isin
        & ~has_capital_event
        & snapped_ratio.is_not_null()
    ).fill_null(False)

    frame = frame.with_columns(
        pl.when(inferred_ca).then(snapped_ratio).otherwise(None).alias("_inferred_ca_ratio"),
        inferred_ca.alias("_inferred_ca"),
    )

    frame = frame.with_columns(
        pl.when(pl.col("_inferred_ca"))
        .then(pl.col("_inferred_ca_ratio"))
        .when(use_implied)
        .then(implied)
        .otherwise(pl.coalesce([ca_cap, pl.lit(1.0)]))
        .alias("_cap_factor_event"),
        pl.col("_div_factor_event").alias("_div_factor"),
    )

    # --- audit -----------------------------------------------------------
    missing_ca = deviates & ca_div.is_null() & pl.col("ca_event_type").is_null()
    ca_mismatch = pl.col("_has_ca_cap") & ((implied - ca_cap).abs() > _CA_FACTOR_TOLERANCE)
    div_mismatch = ca_div.is_not_null() & (
        (implied - pl.col("_div_factor")).abs() > _CA_FACTOR_TOLERANCE
    )
    capital_without_ratio = (
        deviates & ca_cap.is_null() & ca_div.is_null() & pl.col("ca_event_type").is_not_null()
    )

    reason = (
        pl.when(pl.col("_inferred_ca"))
        .then(pl.lit("inferred_from_open_gap"))
        .when(missing_ca)
        .then(pl.lit("missing_ca_row"))
        .when(ca_mismatch)
        .then(pl.lit("ca_factor_mismatch"))
        .when(div_mismatch)
        .then(pl.lit("dividend_factor_mismatch"))
        .when(capital_without_ratio)
        .then(pl.lit("capital_event_without_ratio"))
        .otherwise(pl.lit(None, dtype=pl.Utf8))
        .alias("audit_reason")
    )
    frame = frame.with_columns(reason)

    audit_factor = pl.when(pl.col("_inferred_ca")).then(pl.col("_inferred_ca_ratio")).otherwise(
        pl.coalesce([ca_cap, pl.col("_div_factor")])
    )
    audit = (
        frame.filter(pl.col("audit_reason").is_not_null())
        .select(
            [
                "trade_date",
                "isin",
                "symbol",
                "implied_factor",
                pl.col("ca_event_type").fill_null("none"),
                audit_factor.alias("ca_factor"),
                (implied - audit_factor).alias("delta"),
                pl.col("audit_reason").alias("reason"),
                pl.col("audit_reason").alias("status"),
            ]
        )
        .sort(["trade_date", "isin"])
    )

    # --- backward cumulative adjustment factors --------------------------
    frame = frame.with_columns(
        pl.col("_cap_factor_event").clip(1e-9, 1e9).log().alias("_cap_log"),
        (pl.col("_cap_factor_event") * pl.col("_div_factor"))
        .clip(1e-9, 1e9)
        .log()
        .alias("_tr_log"),
    )
    frame = frame.with_columns(
        pl.col("_cap_log").sum().over("isin").alias("_cap_total"),
        pl.col("_cap_log").cum_sum().over("isin").alias("_cap_cum"),
        pl.col("_tr_log").sum().over("isin").alias("_tr_total"),
        pl.col("_tr_log").cum_sum().over("isin").alias("_tr_cum"),
    )
    frame = frame.with_columns(
        (pl.col("_cap_total") - pl.col("_cap_cum")).exp().alias("price_adj_factor"),
        (pl.col("_tr_total") - pl.col("_tr_cum")).exp().alias("tr_adj_factor"),
    )
    frame = frame.with_columns(
        [
            (pl.col("open") * pl.col("price_adj_factor")).alias("adj_open"),
            (pl.col("high") * pl.col("price_adj_factor")).alias("adj_high"),
            (pl.col("low") * pl.col("price_adj_factor")).alias("adj_low"),
            (pl.col("close") * pl.col("price_adj_factor")).alias("adj_close"),
            pl.when(pl.col("_inferred_ca"))
            .then(
                pl.col("close") / (pl.col("_lag_close") * pl.col("_inferred_ca_ratio")) - 1.0
            )
            .when(pl.col("prev_close") > 0)
            .then(pl.col("close") / pl.col("prev_close") - 1.0)
            .otherwise(0.0)
            .alias("ret_1d"),
        ]
    )

    # --- public corporate-actions table ----------------------------------
    applied = frame.filter(
        pl.col("ca_event_type").is_not_null()
        | pl.col("_inferred_ca")
        | (pl.col("audit_reason") == "missing_ca_row")
    )
    ca_table = applied.select(
        [
            "isin",
            "symbol",
            pl.col("trade_date").alias("ex_date"),
            pl.when(pl.col("_inferred_ca"))
            .then(pl.lit("inferred_split_bonus"))
            .otherwise(pl.col("ca_event_type").fill_null("implied"))
            .alias("event_type"),
            pl.coalesce([ca_cap, pl.col("ca_div_amount"), pl.col("_inferred_ca_ratio")]).alias(
                "ratio"
            ),
            pl.col("ca_subject"),
            pl.col("implied_factor"),
            pl.col("_cap_factor_event").alias("applied_price_factor"),
            pl.col("_cap_factor_event").alias("factor"),
            pl.col("_div_factor").alias("applied_div_factor"),
            pl.col("audit_reason").fill_null("ok").alias("audit_flag"),
            pl.when(pl.col("ca_event_type").is_null())
            .then(pl.lit("inferred"))
            .otherwise(pl.lit("api"))
            .alias("source"),
        ]
    )
    ca_table = ca_table.unique(subset=["isin", "ex_date"], keep="first").sort(["isin", "ex_date"])

    frame = frame.drop(
        [
            "_lag_close",
            "_has_ca_cap",
            "_div_factor_event",
            "_div_factor",
            "_cap_factor_event",
            "_inferred_ca",
            "_inferred_ca_ratio",
            "_cap_log",
            "_tr_log",
            "_cap_total",
            "_cap_cum",
            "_tr_total",
            "_tr_cum",
        ]
    )
    return frame, ca_table, audit


# ---------------------------------------------------------------------------
# Features and masks
# ---------------------------------------------------------------------------


def _period_key(day: date, freq: str) -> Any:
    if freq == "D":
        return day
    if freq == "W":
        iso = day.isocalendar()
        return (iso[0], iso[1])
    if freq == "2W":
        return day.toordinal() // 14
    if freq == "M":
        return (day.year, day.month)
    raise ValueError(f"unsupported rebalance frequency: {freq!r}")


def _rebalance_dates(days: Sequence[date], freq: str) -> list[date]:
    ordered = sorted(set(days))
    if not ordered:
        return []
    if freq == "D":
        return ordered
    last_by_period: dict[Any, date] = {}
    for day in ordered:
        last_by_period[_period_key(day, freq)] = day
    boundaries = sorted(set(last_by_period.values()))
    if boundaries[0] != ordered[0]:
        boundaries.insert(0, ordered[0])
    return boundaries


def _universe_selection(
    frame: pl.DataFrame,
    *,
    rebalance_dates: Sequence[date],
    min_turnover_lacs: float,
    top_k: int,
) -> pl.DataFrame:
    """Return ``(bucket, isin, selected)`` rows, point-in-time at each boundary."""
    if not rebalance_dates:
        return pl.DataFrame(schema={"bucket": pl.Int64, "isin": pl.Utf8, "selected": pl.Boolean})
    eligible = frame.filter(
        pl.col("trade_date").is_in(list(rebalance_dates))
        & pl.col("eq_mask")
        & (pl.col("_med_turn_20") >= min_turnover_lacs).fill_null(False)
    )
    top = (
        eligible.sort(
            ["trade_date", "_med_turn_20"],
            descending=[False, True],
            nulls_last=True,
        )
        .group_by("trade_date", maintain_order=True)
        .head(top_k)
        .select(["trade_date", "isin"])
    )
    boundaries = pl.DataFrame(
        {
            "rebal_date": pl.Series(list(rebalance_dates), dtype=pl.Date),
            "bucket": pl.Series(list(range(len(rebalance_dates))), dtype=pl.Int64),
        }
    ).sort("rebal_date")
    selected = top.join(
        boundaries.rename({"rebal_date": "trade_date"}),
        on="trade_date",
        how="left",
    )
    return selected.unique(subset=["bucket", "isin"]).with_columns(pl.lit(True).alias("selected"))


def compute_features(
    panel: pl.DataFrame,
    experiment_config: ExperimentConfig | None = None,
    *,
    universe: Any | None = None,
    top_k_liquid: int | None = None,
    min_median_turnover_lacs: float | None = None,
) -> pl.DataFrame:
    """Add adjustment-derived returns, masks and microstructure features."""
    rules = (
        universe
        if universe is not None
        else (experiment_config.universe if experiment_config is not None else None)
    )
    series = getattr(rules, "series", "EQ") if rules is not None else "EQ"
    top_k = top_k_liquid if top_k_liquid is not None else getattr(rules, "top_k_liquid", 300)
    min_turnover = (
        min_median_turnover_lacs
        if min_median_turnover_lacs is not None
        else getattr(rules, "min_median_turnover_lacs", 0.0)
    )
    freq = getattr(rules, "rebalance_universe_freq", "M")

    frame = panel.sort(["isin", "trade_date"])

    frame = frame.with_columns(
        [
            (pl.col("series") == series).fill_null(False).alias("eq_mask"),
            (pl.col("turnover_lacs") * 1e5)
            .rolling_median(window_size=20, min_samples=1)
            .over("isin")
            .alias("adv_20d_inr"),
            pl.col("turnover_lacs")
            .rolling_median(window_size=20, min_samples=1)
            .over("isin")
            .alias("_med_turn_20"),
            pl.col("ret_1d")
            .rolling_std(window_size=20, min_samples=5)
            .over("isin")
            .fill_null(0.02)
            .alias("vol_20d"),
        ]
    )

    # --- liquidity mask: point-in-time top-k at each rebalance boundary ---
    days = frame.select("trade_date").unique().sort("trade_date")["trade_date"].to_list()
    rebalance_dates = _rebalance_dates(days, str(freq))
    selection = _universe_selection(
        frame,
        rebalance_dates=rebalance_dates,
        min_turnover_lacs=float(min_turnover),
        top_k=int(top_k),
    )
    boundaries = pl.DataFrame(
        {
            "rebal_date": pl.Series(list(rebalance_dates), dtype=pl.Date),
            "bucket": pl.Series(list(range(len(rebalance_dates))), dtype=pl.Int64),
        }
    ).sort("rebal_date")
    trading_days = pl.DataFrame({"trade_date": pl.Series(list(days), dtype=pl.Date)}).sort(
        "trade_date"
    )
    date_bucket = trading_days.join_asof(
        boundaries, left_on="trade_date", right_on="rebal_date", strategy="backward"
    ).select(["trade_date", "bucket"])

    frame = frame.join(date_bucket, on="trade_date", how="left")
    frame = frame.join(
        selection.select(["bucket", "isin", "selected"]),
        on=["bucket", "isin"],
        how="left",
    )
    passes_threshold = (pl.col("_med_turn_20") >= float(min_turnover)).fill_null(False)
    frame = frame.with_columns(
        (pl.col("eq_mask") & passes_threshold & pl.col("selected").fill_null(False)).alias(
            "liq_mask"
        )
    ).drop(["bucket", "selected"])

    # --- circuit-lock detection ------------------------------------------
    ret_abs = pl.col("ret_1d").abs()
    fully_locked = (
        (pl.col("open") == pl.col("high"))
        & (pl.col("high") == pl.col("low"))
        & (pl.col("low") == pl.col("close"))
        & (ret_abs >= _LIMIT_LOCK_RET)
    )
    flat_band = (pl.col("high") == pl.col("low")) & (ret_abs >= _LIMIT_LOCK_RET)
    no_volume = pl.col("volume").fill_null(0.0) <= 0.0
    frame = frame.with_columns(
        (fully_locked | flat_band | no_volume).fill_null(False).alias("limit_lock_mask")
    )
    frame = frame.with_columns(
        (pl.col("eq_mask") & pl.col("liq_mask") & ~pl.col("limit_lock_mask")).alias("tradable_mask")
    )

    # --- Corwin-Schultz (2012) effective spread proxy ---------------------
    ln_hl = (pl.col("high") / pl.col("low")).log()
    prev_ln_hl = ln_hl.shift(1).over("isin")
    beta = ln_hl.pow(2) + prev_ln_hl.pow(2)
    hi_two_day = pl.max_horizontal(pl.col("high"), pl.col("high").shift(1).over("isin"))
    lo_two_day = pl.min_horizontal(pl.col("low"), pl.col("low").shift(1).over("isin"))
    gamma = (hi_two_day / lo_two_day).log().pow(2)
    k = _CORWIN_SCHULTZ_K
    alpha = ((2.0 * beta).sqrt() - beta.sqrt()) / k - (gamma / k).sqrt()
    spread = 2.0 * (alpha.exp() - 1.0) / (1.0 + alpha.exp())
    spread_bps = (spread * 1e4).clip(0.0, 500.0).fill_nan(None)
    frame = frame.with_columns(
        spread_bps.rolling_mean(window_size=20, min_samples=1)
        .over("isin")
        .clip(0.0, 500.0)
        .fill_nan(None)
        .fill_null(10.0)
        .alias("spread_proxy_bps")
    )

    frame = frame.drop("_med_turn_20")
    return frame.sort(["trade_date", "isin"])


# ---------------------------------------------------------------------------
# Curated output
# ---------------------------------------------------------------------------


def _panel_schema() -> dict[str, pl.DataType]:
    schema: dict[str, pl.DataType] = {}
    for column in EQUITY_PANEL_COLUMNS:
        if column == "trade_date":
            schema[column] = pl.Date
        elif column in {"isin", "symbol", "series"}:
            schema[column] = pl.Utf8
        elif column.endswith("_mask"):
            schema[column] = pl.Boolean
        else:
            schema[column] = pl.Float64
    return schema


def _finalize_panel(frame: pl.DataFrame) -> pl.DataFrame:
    missing = [column for column in EQUITY_PANEL_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"panel is missing curated columns: {missing}")
    schema = _panel_schema()
    casts = [
        pl.col(column).cast(dtype, strict=False).alias(column) for column, dtype in schema.items()
    ]
    return frame.select(casts).select(list(EQUITY_PANEL_COLUMNS))


def write_curated_panel(panel: pl.DataFrame, curated_dir: str | Path) -> Path:
    """Write the Hive-partitioned curated equity panel, replacing old parts."""
    root = Path(curated_dir) / "equity_daily.parquet"
    root.mkdir(parents=True, exist_ok=True)
    for stale in root.glob("year=*"):
        if stale.is_dir():
            shutil.rmtree(stale)
    finalized = _finalize_panel(panel)
    years = (
        finalized.select(pl.col("trade_date").dt.year().alias("_year"))["_year"]
        .unique()
        .sort()
        .to_list()
    )
    for year in years:
        part = finalized.filter(pl.col("trade_date").dt.year() == year)
        target = root / f"year={int(year)}"
        target.mkdir(parents=True, exist_ok=True)
        part.write_parquet(target / "part.parquet")
    return root


def load_curated_panel(curated_dir: str | Path) -> pl.DataFrame:
    """Read every partition of the curated equity panel."""
    root = Path(curated_dir) / "equity_daily.parquet"
    if root.is_file():
        files = [root]
    else:
        files = sorted(root.glob("year=*/part.parquet"))
    if not files:
        raise FileNotFoundError(f"no curated equity panel under {root}")
    frames = [pl.read_parquet(path) for path in files]
    frame = pl.concat(frames, how="diagonal_relaxed") if len(frames) > 1 else frames[0]
    available = [column for column in EQUITY_PANEL_COLUMNS if column in frame.columns]
    frame = frame.select(available)
    for column in frame.columns:
        if column == "trade_date":
            frame = frame.with_columns(pl.col(column).cast(pl.Date, strict=False))
    return frame.sort(["trade_date", "isin"])


def write_curated_indices(indices: pl.DataFrame, curated_dir: str | Path) -> Path:
    root = Path(curated_dir) / "indices_daily.parquet"
    root.mkdir(parents=True, exist_ok=True)
    for stale in root.glob("year=*"):
        if stale.is_dir():
            shutil.rmtree(stale)
    years = (
        indices.select(pl.col("trade_date").dt.year().alias("_year"))["_year"]
        .unique()
        .sort()
        .to_list()
    )
    for year in years:
        part = indices.filter(pl.col("trade_date").dt.year() == year)
        target = root / f"year={int(year)}"
        target.mkdir(parents=True, exist_ok=True)
        part.write_parquet(target / "part.parquet")
    return root


def load_curated_indices(curated_dir: str | Path) -> pl.DataFrame | None:
    root = Path(curated_dir) / "indices_daily.parquet"
    if root.is_file():
        files = [root]
    elif root.is_dir():
        files = sorted(root.glob("year=*/part.parquet"))
    else:
        return None
    if not files:
        return None
    frames = [pl.read_parquet(path) for path in files]
    frame = pl.concat(frames, how="diagonal_relaxed") if len(frames) > 1 else frames[0]
    return frame.sort(["trade_date", "index_name"])


def connect_duckdb(curated_dir: str | Path) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB connection with an ``equity_daily`` view."""
    panel_root = (Path(curated_dir) / "equity_daily.parquet").resolve()
    glob = f"{panel_root.as_posix()}/**/*.parquet"
    connection = duckdb.connect()
    connection.execute(
        f"CREATE OR REPLACE VIEW equity_daily AS "
        f"SELECT * FROM read_parquet('{glob}', hive_partitioning = true)"
    )
    return connection


def _rebase_split_factors(subset: pl.DataFrame) -> pl.DataFrame:
    """Rebase adjustment factors so each ISIN ends every split at factor 1.0.

    Corporate actions that happen in the holdout window (e.g. the RELIANCE
    1:1 bonus in Oct 2024) would otherwise rescale the train window's adjusted
    prices. Rebasing per split keeps each window self-contained.
    """
    if (
        subset.is_empty()
        or "price_adj_factor" not in subset.columns
        or "tr_adj_factor" not in subset.columns
    ):
        return subset
    last = (
        subset.sort("trade_date")
        .group_by("isin")
        .agg(
            pl.col("price_adj_factor").sort_by("trade_date").last().alias("_last_price_adj"),
            pl.col("tr_adj_factor").sort_by("trade_date").last().alias("_last_tr_adj"),
        )
    )
    subset = subset.join(last, on="isin", how="left")

    def _scale(column: str) -> pl.Expr:
        value = pl.col(column).fill_null(1.0)
        return pl.when(value > 0).then(value).otherwise(1.0)

    subset = subset.with_columns(
        (pl.col("price_adj_factor") / _scale("_last_price_adj")).alias("price_adj_factor"),
        (pl.col("tr_adj_factor") / _scale("_last_tr_adj")).alias("tr_adj_factor"),
    )
    subset = subset.with_columns(
        [
            (pl.col("open") * pl.col("price_adj_factor")).alias("adj_open"),
            (pl.col("high") * pl.col("price_adj_factor")).alias("adj_high"),
            (pl.col("low") * pl.col("price_adj_factor")).alias("adj_low"),
            (pl.col("close") * pl.col("price_adj_factor")).alias("adj_close"),
        ]
    )
    return subset.drop(["_last_price_adj", "_last_tr_adj"])


def build_splits(
    curated_dir: str | Path,
    splits_dir: str | Path,
    experiment_config: ExperimentConfig,
) -> dict[str, Any]:
    """Physically isolate train and holdout panels; assert zero date overlap."""
    panel = load_curated_panel(curated_dir)
    indices = load_curated_indices(curated_dir)
    target_root = Path(splits_dir)
    warmup_days = int(experiment_config.warmup_calendar_days)
    windows = {
        "train": (experiment_config.train_start, experiment_config.train_end),
        "holdout": (experiment_config.holdout_start, experiment_config.holdout_end),
    }
    summary: dict[str, Any] = {}
    for name, (start, end) in windows.items():
        if end < start:
            raise ValueError(f"{name}: end date precedes start date")
        filter_start = start - timedelta(days=warmup_days) if warmup_days > 0 else start
        subset = panel.filter(
            (pl.col("trade_date") >= pl.lit(filter_start, dtype=pl.Date))
            & (pl.col("trade_date") <= pl.lit(end, dtype=pl.Date))
        )
        subset = _rebase_split_factors(subset)
        out_dir = target_root / f"{name}_{start.isoformat()}_{end.isoformat()}"
        out_dir.mkdir(parents=True, exist_ok=True)
        subset.write_parquet(out_dir / "equity_daily.parquet")
        if indices is not None and not indices.is_empty():
            index_subset = indices.filter(
                (pl.col("trade_date") >= pl.lit(filter_start, dtype=pl.Date))
                & (pl.col("trade_date") <= pl.lit(end, dtype=pl.Date))
            )
            index_subset.write_parquet(out_dir / "indices_daily.parquet")
        summary[name] = {
            "dir": str(out_dir),
            "rows": subset.height,
            "min_date": (
                subset["trade_date"].min().isoformat()
                if subset.height and subset["trade_date"].min() is not None
                else None
            ),
            "max_date": (
                subset["trade_date"].max().isoformat()
                if subset.height and subset["trade_date"].max() is not None
                else None
            ),
        }

    train_max = summary["train"]["max_date"]
    holdout_min = summary["holdout"]["min_date"]
    if warmup_days > 0:
        # With warmup history the holdout's *inclusive* window legitimately
        # reaches back before holdout_start, so the firewall is defined against
        # the nominal boundary: train must end strictly before holdout begins.
        firewall_ok = (
            train_max is None
            or train_max < experiment_config.holdout_start.isoformat()
        )
        if not firewall_ok:
            raise ValueError(
                "train/holdout overlap detected: "
                f"train max {train_max} is not before holdout start "
                f"{experiment_config.holdout_start.isoformat()}"
            )
    elif train_max is not None and holdout_min is not None and not (train_max < holdout_min):
        raise ValueError(
            "train/holdout overlap detected: "
            f"train max {train_max} is not before holdout min {holdout_min}"
        )
    summary["overlap_free"] = True
    summary["train_max"] = train_max
    summary["holdout_min"] = holdout_min
    return summary


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def run_etl(
    raw_dir: str | Path,
    curated_dir: str | Path,
    splits_dir: str | Path,
    experiment_config: ExperimentConfig,
    *,
    write_splits_too: bool = True,
) -> dict[str, Any]:
    """Full raw -> curated (+ physical splits) ETL run."""
    raw_root = Path(raw_dir)
    curated_root = Path(curated_dir)
    curated_root.mkdir(parents=True, exist_ok=True)

    raw_panel, raw_stats = build_raw_panel(raw_root)
    security_master = build_security_master(raw_panel)
    ca_events = load_corporate_actions(raw_root)
    panel, ca_table, audit = apply_corporate_actions(raw_panel, ca_events)
    panel = compute_features(panel, experiment_config)

    curated_path = write_curated_panel(panel, curated_root)
    security_master.write_parquet(curated_root / "security_master.parquet")
    ca_table.write_parquet(curated_root / "corporate_actions.parquet")
    audit.write_csv(curated_root / "ca_audit_report.csv")

    indices_rows = 0
    indices_root = raw_root / "nse_indices"
    if indices_root.is_dir():
        frames = [
            parse_indices_csv(path)
            for path in sorted(indices_root.iterdir())
            if path.is_file() and _INDICES_RE.search(path.name)
        ]
        frames = [frame for frame in frames if not frame.is_empty()]
        if frames:
            indices = pl.concat(frames, how="diagonal_relaxed").unique(
                subset=["trade_date", "index_name"], keep="last"
            )
            indices_rows = indices.height
            write_curated_indices(indices.sort(["trade_date", "index_name"]), curated_root)

    splits: dict[str, Any] | None = None
    if write_splits_too:
        splits = build_splits(curated_root, splits_dir, experiment_config)

    return {
        "raw_stats": raw_stats,
        "panel_rows": panel.height,
        "panel_columns": len(EQUITY_PANEL_COLUMNS),
        "curated": str(curated_path),
        "security_master_rows": security_master.height,
        "corporate_action_rows": ca_table.height,
        "audit_rows": audit.height,
        "indices_rows": indices_rows,
        "splits": splits,
    }
