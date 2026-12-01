"""Offline unit tests for Wave 2A ingestion, Kite chunking and the ETL.

No test touches the network: HTTP is exercised through ``httpx.MockTransport``
and the ETL runs against a small synthetic NSE archive tree written to a
temporary directory.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest

from stratminer.ingest import etl
from stratminer.ingest.etl import (
    build_raw_panel,
    build_security_master,
    build_splits,
    connect_duckdb,
    load_curated_panel,
    parse_corporate_actions_subject,
    parse_indices_csv,
    parse_legacy_cm_zip,
    parse_sec_bhavdata_full,
    parse_udiff_cm_zip,
    run_etl,
)
from stratminer.ingest.kite_adapter import (
    CHUNK_DAYS,
    compute_date_chunks,
    download_equity_backfill,
    fetch_instrument_history,
    is_kite_configured,
)
from stratminer.ingest.nse_downloader import NseDownloader
from stratminer.types import EQUITY_PANEL_COLUMNS, ExperimentConfig, UniverseRules, VerifyGates

# ---------------------------------------------------------------------------
# Synthetic archive fixtures
# ---------------------------------------------------------------------------

DAYS: list[date] = [
    date(2024, 1, 1),
    date(2024, 1, 2),
    date(2024, 1, 3),
    date(2024, 1, 4),
    date(2024, 1, 5),
    date(2024, 1, 8),
    date(2024, 1, 9),
    date(2024, 1, 10),
    date(2024, 1, 11),
    date(2024, 1, 12),
]

ALPHA_ISIN = "INE001A01001"
BETA_ISIN = "INE002A01002"
GAMMA_ISIN = "INE003A01003"
RENAMED_ISIN = "INE004A01004"
LOCKED_ISIN = "INE005A01005"

# (symbol(s), isin, closes, per-index overrides, volume)
STOCK_SPECS: list[tuple[object, str, list[float], dict[int, dict[str, float]], int]] = [
    (
        "ALPHA",
        ALPHA_ISIN,
        [1000.0, 1005.0, 1010.0, 1008.0, 202.0, 204.0, 206.0, 208.0, 205.0, 207.0],
        {4: {"prev_close": 201.6}, 8: {"prev_close": 203.0}},
        1000,
    ),
    (
        "BETA",
        BETA_ISIN,
        [500.0, 505.0, 510.0, 512.0, 515.0, 258.0, 260.0, 262.0, 264.0, 266.0],
        {5: {"prev_close": 257.5}},
        5000,
    ),
    (
        "GAMMA",
        GAMMA_ISIN,
        [500.0, 505.0, 510.0, 515.0, 520.0, 522.0, 520.0, 418.0, 420.0, 422.0],
        {7: {"prev_close": 416.0}},
        2000,
    ),
    (
        ("MCDOWELL-N", "UNITDSPR"),
        RENAMED_ISIN,
        [900.0, 902.0, 904.0, 906.0, 908.0, 910.0, 912.0, 914.0, 916.0, 918.0],
        {},
        800,
    ),
    (
        "LOCKED",
        LOCKED_ISIN,
        [100.0, 100.0, 105.0, 105.0, 106.0, 107.0, 108.0, 109.0, 110.0, 111.0],
        {2: {"open": 105.0, "high": 105.0, "low": 105.0, "close": 105.0, "prev_close": 100.0}},
        3000,
    ),
]

RENAME_INDEX = 6  # 2024-01-09: MCDOWELL-N -> UNITDSPR


def _symbol(spec_symbol: object, index: int) -> str:
    if isinstance(spec_symbol, tuple):
        return spec_symbol[0] if index < RENAME_INDEX else spec_symbol[1]
    return str(spec_symbol)


def _stock_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for spec_symbol, isin, closes, overrides, volume in STOCK_SPECS:
        previous: float | None = None
        for index, day in enumerate(DAYS):
            close = float(closes[index])
            row: dict[str, object] = {
                "trade_date": day,
                "isin": isin,
                "symbol": _symbol(spec_symbol, index),
                "series": "EQ",
                "open": close - 1.0,
                "high": close + 2.0,
                "low": close - 2.0,
                "close": close,
                "prev_close": previous if previous is not None else close - 1.0,
                "volume": float(volume),
                "turnover_lacs": float(volume) * close / 1e5,
                "deliv_qty": float(volume) * 0.4,
                "deliv_per": 40.0,
            }
            row.update(overrides.get(index, {}))
            rows.append(row)
            previous = float(row["close"])  # type: ignore[arg-type]
    return rows


def _write_sec_csv(path: Path, rows: list[dict[str, object]], day: date) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "SYMBOL",
        "SERIES",
        "DATE1",
        "PREV_CLOSE",
        "OPEN_PRICE",
        "HIGH_PRICE",
        "LOW_PRICE",
        "LAST_PRICE",
        "CLOSE_PRICE",
        "AVG_PRICE",
        "TTL_TRD_QNTY",
        "TURNOVER_LACS",
        "NO_OF_TRADES",
        "DELIV_QTY",
        "DELIV_PER",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([f" {name} " for name in header])
        for row in rows:
            if row["trade_date"] != day:
                continue
            writer.writerow(
                [
                    f" {row['symbol']} ",
                    f" {row['series']} ",
                    f" {day.strftime('%d-%b-%Y')} ",
                    row["prev_close"],
                    row["open"],
                    row["high"],
                    row["low"],
                    row["close"],
                    row["close"],
                    row["close"],
                    row["volume"],
                    row["turnover_lacs"],
                    10,
                    row["deliv_qty"],
                    row["deliv_per"],
                ]
            )


def _write_udiff_zip(path: Path, rows: list[dict[str, object]], day: date) -> None:
    header = [
        "TradDt",
        "BizDt",
        "Sgmt",
        "Src",
        "FinInstrmTp",
        "FinInstrmId",
        "ISIN",
        "TckrSymb",
        "SctySrs",
        "XpryDt",
        "FininstrmActlXpryDt",
        "StrkPric",
        "OptnTp",
        "FinInstrmNm",
        "OpnPric",
        "HghPric",
        "LwPric",
        "ClsPric",
        "LastPric",
        "PrvsClsgPric",
        "UndrlygPric",
        "SttlmPric",
        "OpnIntrst",
        "ChngInOpnIntrst",
        "TtlTradgVol",
        "TtlTrfVal",
        "TtlNbOfTxs",
        "SsnId",
        "NewBrdLotQty",
        "Rmks",
        "Rsvd01",
        "Rsvd02",
        "Rsvd03",
        "Rsvd04",
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        if row["trade_date"] != day:
            continue
        writer.writerow(
            [
                day.isoformat(),
                day.isoformat(),
                "CM",
                "NSE",
                "STK",
                1,
                row["isin"],
                row["symbol"],
                row["series"],
                "",
                "",
                "",
                "",
                row["symbol"],
                row["open"],
                row["high"],
                row["low"],
                row["close"],
                row["close"],
                row["prev_close"],
                "",
                "",
                "",
                "",
                row["volume"],
                float(row["turnover_lacs"]) * 1e5,  # type: ignore[arg-type]
                10,
                "",
                "",
                "",
                "",
                "",
                "",
                "",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("bhav.csv", buffer.getvalue())


def _write_legacy_zip(path: Path, rows: list[dict[str, object]], day: date) -> None:
    header = [
        "SYMBOL",
        "SERIES",
        "DATE1",
        "PREV_CLOSE",
        "OPEN_PRICE",
        "HIGH_PRICE",
        "LOW_PRICE",
        "CLOSE_PRICE",
        "TTL_TRD_QNTY",
        "TURNOVER_LACS",
        "DELIV_QTY",
        "DELIV_PER",
    ]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        if row["trade_date"] != day:
            continue
        writer.writerow(
            [
                row["symbol"],
                row["series"],
                day.strftime("%d-%b-%Y"),
                row["prev_close"],
                row["open"],
                row["high"],
                row["low"],
                row["close"],
                row["volume"],
                row["turnover_lacs"],
                row["deliv_qty"],
                row["deliv_per"],
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    filename = f"cm{day:%d}{day.strftime('%b').upper()}{day:%Y}bhav.csv"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(filename, buffer.getvalue())


def _write_indices_csv(path: Path, day: date) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "Index Name",
        "Index Date",
        "Open Index Value",
        "High Index Value",
        "Low Index Value",
        "Closing Index Value",
        "Points Change",
        "Change(%)",
        "Volume",
        "Turnover (Rs. cr.)",
        "P/E",
        "P/B",
        "Div Yield",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        stamp = day.strftime("%d-%m-%Y")
        writer.writerow(
            ["NIFTY 50", stamp, 21000, 21200, 20900, 21100, 5.5, 0.1, 1, 10, 22.5, 3.5, 1.2]
        )
        writer.writerow(
            ["Nifty 500", stamp, 18000, 18100, 17900, 18050, 4.0, 0.2, 2, 11, 21.0, 3.0, 1.1]
        )
        writer.writerow(
            ["India VIX", stamp, 13.0, 14.0, 12.5, 13.5, -0.2, -1.5, 0, 0, "-", "-", "-"]
        )


def _write_ca_json(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [
        {
            "symbol": "ALPHA",
            "series": "EQ",
            "isin": ALPHA_ISIN,
            "subject": (
                "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
            ),
            "exDate": "05-Jan-2024",
            "comp": "ALPHA LTD",
        },
        {
            "symbol": "BETA",
            "series": "EQ",
            "isin": BETA_ISIN,
            "subject": "Bonus 1:1",
            "exDate": "08-Jan-2024",
            "comp": "BETA LTD",
        },
        {
            "symbol": "ALPHA",
            "series": "EQ",
            "isin": ALPHA_ISIN,
            "subject": "Dividend - Rs 5 Per Share",
            "exDate": "11-Jan-2024",
            "comp": "ALPHA LTD",
        },
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")


def _build_raw_tree(raw_dir: Path) -> Path:
    rows = _stock_rows()
    for day in DAYS:
        _write_sec_csv(
            raw_dir / "nse_full_bhav" / f"sec_bhavdata_full_{day:%d%m%Y}.csv",
            rows,
            day,
        )
        _write_udiff_zip(
            raw_dir / "nse_udiff_cm" / f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip",
            rows,
            day,
        )
    for day in (DAYS[0], DAYS[4]):
        _write_indices_csv(raw_dir / "nse_indices" / f"ind_close_all_{day:%d%m%Y}.csv", day)
    _write_ca_json(raw_dir / "nse_ca_snapshots" / "ca_2024-01-01_2024-01-12.json")
    return raw_dir


def _experiment_config() -> ExperimentConfig:
    return ExperimentConfig(
        experiment_id="test_exp",
        train_start=date(2024, 1, 1),
        train_end=date(2024, 1, 5),
        holdout_start=date(2024, 1, 8),
        holdout_end=date(2024, 1, 12),
        universe=UniverseRules(
            series="EQ",
            min_median_turnover_lacs=1.0,
            top_k_liquid=10,
            rebalance_universe_freq="M",
        ),
        initial_capital_inr=1_000_000.0,
        mining_cost_profile="mining_light",
        verify_cost_profiles=["gross"],
        verify_gates=VerifyGates(
            min_dsr=0.95,
            max_pbo=0.30,
            trim_top_pct=0.05,
            min_trimmed_sharpe=0.5,
            min_trades=30,
        ),
    )


@pytest.fixture(scope="module")
def etl_run(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    root = tmp_path_factory.mktemp("stratminer_etl")
    raw = _build_raw_tree(root / "raw")
    summary = run_etl(raw, root / "curated", root / "splits", _experiment_config())
    panel = load_curated_panel(root / "curated")
    return {
        "root": root,
        "raw": raw,
        "curated": root / "curated",
        "splits": root / "splits",
        "summary": summary,
        "panel": panel,
    }


# ---------------------------------------------------------------------------
# NSE downloader
# ---------------------------------------------------------------------------


def test_downloader_skips_weekends_and_404_holidays(tmp_path: Path) -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        if request.url.path.endswith("ind_close_all_03012024.csv"):
            return httpx.Response(404)
        return httpx.Response(200, content=b"payload")

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    records = downloader.download_range(date(2024, 1, 1), date(2024, 1, 8), kinds=("indices",))
    by_day = {record.trade_date: record for record in records}

    assert by_day[date(2024, 1, 3)].status == "holiday"
    assert by_day[date(2024, 1, 5)].status == "downloaded"
    assert date(2024, 1, 6) not in by_day  # Saturday
    assert date(2024, 1, 7) not in by_day  # Sunday
    assert not any("06" in path for path in requested if "06012024" in path)
    assert not any("07012024" in path for path in requested)
    assert len(records) == 6


def test_downloader_retries_503_and_writes_manifest(tmp_path: Path) -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=b"SYMBOL,SERIES\nABC,EQ\n")

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        max_retries=3,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    record = downloader.download_date(date(2024, 1, 2), "sec_bhavdata_full")

    assert record.status == "downloaded"
    assert attempts["count"] == 3
    assert record.path is not None
    assert record.path.read_bytes().startswith(b"SYMBOL")

    manifest = json.loads((tmp_path / "download_manifest.json").read_text())
    entries = manifest["entries"]
    key = "nse_full_bhav/sec_bhavdata_full_02012024.csv"
    assert key in entries
    assert entries[key]["downloaded_at_utc"].endswith("+00:00")
    assert manifest["generated_at_utc"].endswith("+00:00")


def test_downloader_skips_files_already_on_disk(tmp_path: Path) -> None:
    dest = tmp_path / "nse_full_bhav" / "sec_bhavdata_full_02012024.csv"
    dest.parent.mkdir(parents=True)
    dest.write_text("cached", encoding="utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("existing files must not be re-downloaded")

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    record = downloader.download_date(date(2024, 1, 2), "sec_bhavdata_full")
    assert record.status == "skipped"
    assert record.path == dest


def test_legacy_download_uses_get_and_never_head(tmp_path: Path) -> None:
    methods: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(200, content=b"zipbytes")

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    record = downloader.download_date(date(2020, 1, 2), "legacy_cm")

    assert record.status == "downloaded"
    assert methods == ["GET"]
    assert record.path is not None
    assert record.path.name == "cm02JAN2020bhav.csv.zip"


def test_udiff_paths_switch_at_the_2024_boundary(tmp_path: Path) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"payload")

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    before = downloader.download_date(date(2023, 12, 29), "udiff_cm")
    after = downloader.download_date(date(2024, 1, 2), "legacy_cm")
    udiff = downloader.download_date(date(2024, 1, 2), "udiff_cm")

    assert before.status == "not_applicable"
    assert after.status == "not_applicable"
    assert udiff.path is not None
    assert udiff.path.name == "BhavCopy_NSE_CM_0_0_0_20240102_F_0000.csv.zip"


def test_corporate_actions_warms_session_and_writes_json(tmp_path: Path) -> None:
    urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        if request.url.host == "www.nseindia.com" and request.url.path == "/":
            return httpx.Response(200, content=b"<html>cookies</html>")
        return httpx.Response(
            200,
            json=[
                {
                    "symbol": "ALPHA",
                    "isin": ALPHA_ISIN,
                    "subject": "Bonus 1:1",
                    "exDate": "05-Jan-2024",
                }
            ],
        )

    downloader = NseDownloader(
        tmp_path,
        rate_limit_sec=0,
        transport=httpx.MockTransport(handler),
        sleeper=lambda _seconds: None,
    )
    record = downloader.download_corporate_actions(date(2024, 1, 1), date(2024, 1, 12))

    assert record.status == "downloaded"
    assert urls[0].rstrip("/") == "https://www.nseindia.com"
    assert "corporates-corporateActions" in urls[1]
    assert record.path is not None
    assert json.loads(record.path.read_text())[0]["subject"] == "Bonus 1:1"


# ---------------------------------------------------------------------------
# Kite adapter
# ---------------------------------------------------------------------------


class _FakeKite:
    def __init__(self) -> None:
        self.calls: list[tuple[object, date, date, str]] = []

    def historical_data(
        self,
        token: object,
        start: date,
        end: date,
        interval: str,
        continuous: bool = False,
    ) -> list[dict[str, object]]:
        self.calls.append((token, start, end, interval))
        span = (end - start).days + 1
        return [
            {
                "date": start + timedelta(days=offset),
                "open": 100.0,
                "high": 102.0,
                "low": 99.0,
                "close": 101.0,
                "volume": 1000,
            }
            for offset in range(min(span, 3))
        ]


def test_kite_chunks_respect_interval_limits() -> None:
    start, end = date(2015, 1, 1), date(2025, 12, 31)
    for interval, limit in CHUNK_DAYS.items():
        chunks = compute_date_chunks(start, end, interval)
        assert chunks[0][0] == start
        assert chunks[-1][1] == end
        for chunk_start, chunk_end in chunks:
            assert (chunk_end - chunk_start).days + 1 <= limit
        for (_, previous_end), (next_start, _) in zip(chunks, chunks[1:], strict=False):
            assert next_start == previous_end + timedelta(days=1)


def test_kite_chunks_day_60minute_minute() -> None:
    day_chunks = compute_date_chunks(date(2020, 1, 1), date(2025, 12, 31), "day")
    assert len(day_chunks) == 2
    minute_chunks = compute_date_chunks(date(2024, 1, 1), date(2024, 6, 30), "minute")
    assert len(minute_chunks) == 4  # 182 calendar days / 60-day windows
    sixty = compute_date_chunks(date(2024, 1, 1), date(2024, 6, 30), "60minute")
    assert len(sixty) == 1
    with pytest.raises(ValueError):
        compute_date_chunks(date(2024, 1, 1), date(2024, 1, 2), "7minute")
    with pytest.raises(ValueError):
        compute_date_chunks(date(2024, 1, 2), date(2024, 1, 1), "day")


def test_kite_unconfigured_is_graceful(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    monkeypatch.delenv("KITE_ACCESS_TOKEN", raising=False)
    assert is_kite_configured() is False
    monkeypatch.setenv("KITE_API_KEY", "key")
    monkeypatch.setenv("KITE_ACCESS_TOKEN", "token")
    assert is_kite_configured() is True

    monkeypatch.delenv("KITE_API_KEY", raising=False)
    monkeypatch.delenv("KITE_ACCESS_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="not configured"):
        download_equity_backfill(
            {"ALPHA": 42},
            date(2024, 1, 1),
            date(2024, 1, 10),
            tmp_path,
            kite_client=None,
        )


def test_kite_fetch_and_backfill_write_parquet(tmp_path: Path) -> None:
    fake = _FakeKite()
    frame = fetch_instrument_history(
        fake,
        42,
        date(2024, 1, 1),
        date(2024, 1, 10),
        interval="day",
        sleeper=lambda _seconds: None,
    )
    assert not frame.is_empty()
    assert frame.columns[:6] == ["date", "open", "high", "low", "close", "volume"]
    assert frame["date"].dtype == pl.Date

    written = download_equity_backfill(
        {"ALPHA": 42},
        date(2024, 1, 1),
        date(2024, 1, 10),
        tmp_path,
        interval="day",
        kite_client=fake,
        sleeper=lambda _seconds: None,
    )
    path = written["ALPHA"]
    assert path == tmp_path / "day" / "ALPHA.parquet"
    assert pl.read_parquet(path).height > 0


# ---------------------------------------------------------------------------
# Individual parsers
# ---------------------------------------------------------------------------


def test_parse_sec_strips_whitespace_and_nulls_dashes(tmp_path: Path) -> None:
    path = tmp_path / "sec.csv"
    path.write_text(
        " SYMBOL , SERIES , DATE1 , PREV_CLOSE , OPEN_PRICE , HIGH_PRICE ,"
        " LOW_PRICE , CLOSE_PRICE , TTL_TRD_QNTY , TURNOVER_LACS , DELIV_QTY , DELIV_PER \n"
        "  ABC  ,  EQ  ,  02-Jan-2024  ,  100  ,  101  ,  102  ,  99  ,  100.5  ,"
        "  1000  ,  10  ,  -  ,  -  \n",
        encoding="utf-8",
    )
    frame = parse_sec_bhavdata_full(path, expected_date=date(2024, 1, 2))

    assert frame.height == 1
    row = frame.row(0, named=True)
    assert row["symbol"] == "ABC"
    assert row["series"] == "EQ"
    assert row["trade_date"] == date(2024, 1, 2)
    assert row["close"] == pytest.approx(100.5)
    assert row["deliv_qty"] is None
    assert row["deliv_per"] is None


def test_parse_sec_rejects_holiday_fallback_rows(tmp_path: Path) -> None:
    path = tmp_path / "sec.csv"
    path.write_text(
        "SYMBOL,SERIES,DATE1,PREV_CLOSE,OPEN_PRICE,HIGH_PRICE,LOW_PRICE,"
        "CLOSE_PRICE,TTL_TRD_QNTY,TURNOVER_LACS,DELIV_QTY,DELIV_PER\n"
        "ABC,EQ,01-Jan-2024,100,101,102,99,100.5,1000,10,400,40\n",
        encoding="utf-8",
    )
    # 2024-01-01 file served for the 2024-01-02 holiday must be rejected.
    assert parse_sec_bhavdata_full(path, expected_date=date(2024, 1, 2)).is_empty()
    assert parse_sec_bhavdata_full(path, expected_date=date(2024, 1, 1)).height == 1


def test_parse_udiff_and_legacy_zips(tmp_path: Path) -> None:
    rows = _stock_rows()
    day = DAYS[0]
    udiff_path = tmp_path / "bhavcopy.zip"
    _write_udiff_zip(udiff_path, rows, day)
    udiff = parse_udiff_cm_zip(udiff_path)
    assert set(udiff.columns) == {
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
    }
    assert udiff.height == len(STOCK_SPECS)
    assert udiff["isin"].null_count() == 0
    assert udiff.filter(pl.col("symbol") == "ALPHA")["turnover_lacs"][0] == pytest.approx(10.0)

    legacy_path = tmp_path / "legacy.zip"
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "SYMBOL",
            "SERIES",
            "DATE1",
            "PREV_CLOSE",
            "OPEN_PRICE",
            "HIGH_PRICE",
            "LOW_PRICE",
            "CLOSE_PRICE",
            "TTL_TRD_QNTY",
            "TURNOVER_LACS",
            "DELIV_QTY",
            "DELIV_PER",
        ]
    )
    writer.writerow(["OLDCO", "EQ", "02-JAN-2020", 10, 11, 12, 9, 10.5, 500, 5, 200, 40])
    with zipfile.ZipFile(legacy_path, "w") as archive:
        archive.writestr("cm02JAN2020bhav.csv", buffer.getvalue())
    legacy = parse_legacy_cm_zip(legacy_path)
    assert legacy.height == 1
    assert legacy["isin"][0] is None
    assert legacy["trade_date"][0] == date(2020, 1, 2)
    assert legacy["symbol"][0] == "OLDCO"


def test_parse_indices_canonicalises_names(tmp_path: Path) -> None:
    path = tmp_path / "ind_close_all_01012024.csv"
    _write_indices_csv(path, DAYS[0])
    frame = parse_indices_csv(path)
    names = set(frame["index_name"].to_list())
    assert {"Nifty 50", "Nifty 500", "India VIX"} <= names
    vix = frame.filter(pl.col("index_name") == "India VIX").row(0, named=True)
    assert vix["close"] == pytest.approx(13.5)
    assert vix["pe"] is None  # "-" -> null


@pytest.mark.parametrize(
    ("subject", "expected"),
    [
        (
            "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share",
            ("split", 0.2),
        ),
        ("Face Value Split - From Re 1/- Per Share To Rs 10/- Per Share", ("split", 10.0)),
        ("Bonus 1:1", ("bonus", 0.5)),
        ("Bonus 2:1", ("bonus", 1.0 / 3.0)),
        ("Dividend - Rs 15 Per Share", ("dividend", 15.0)),
        ("Interim Dividend - Rs 7.50 Per Share", ("dividend", 7.5)),
        ("Demerger of Undertaking", ("demerger", None)),
        ("Rights Issue of Equity Shares", ("rights", None)),
        ("Annual General Meeting", ("other", None)),
    ],
)
def test_parse_corporate_actions_subject(subject: str, expected: tuple[str, float | None]) -> None:
    event_type, ratio = parse_corporate_actions_subject(subject)
    assert event_type == expected[0]
    if expected[1] is None:
        assert ratio is None
    else:
        assert ratio == pytest.approx(expected[1])


# ---------------------------------------------------------------------------
# ETL: panel, adjustments, masks
# ---------------------------------------------------------------------------


def test_curated_panel_has_exact_canonical_columns(etl_run: dict[str, object]) -> None:
    panel = etl_run["panel"]
    assert isinstance(panel, pl.DataFrame)
    assert panel.columns == list(EQUITY_PANEL_COLUMNS)
    assert len(panel.columns) == 27
    assert panel.height == len(DAYS) * len(STOCK_SPECS)


def test_curated_panel_is_hive_partitioned(etl_run: dict[str, object]) -> None:
    curated = Path(str(etl_run["curated"]))
    parts = sorted((curated / "equity_daily.parquet").glob("year=*/part.parquet"))
    assert [part.parent.name for part in parts] == ["year=2024"]
    assert pl.read_parquet(parts[0]).columns == list(EQUITY_PANEL_COLUMNS)

    connection = connect_duckdb(curated)
    count = connection.execute("SELECT count(*) FROM equity_daily").fetchone()
    assert count is not None and count[0] == len(DAYS) * len(STOCK_SPECS)

    lazy = pl.scan_parquet(str(curated / "equity_daily.parquet"), hive_partitioning=True)
    scanned = lazy.collect()
    assert scanned.height == len(DAYS) * len(STOCK_SPECS)
    assert set(EQUITY_PANEL_COLUMNS) <= set(scanned.columns)
    assert scanned["year"].unique().to_list() == [2024]


def test_split_adjustment_is_backward_and_raw_prices_untouched(
    etl_run: dict[str, object],
) -> None:
    panel = etl_run["panel"]
    alpha = panel.filter(pl.col("isin") == ALPHA_ISIN).sort("trade_date")
    before = alpha.filter(pl.col("trade_date") == date(2024, 1, 4)).row(0, named=True)
    ex_date = alpha.filter(pl.col("trade_date") == date(2024, 1, 5)).row(0, named=True)

    assert before["close"] == pytest.approx(1008.0)  # untouched raw price
    assert before["adj_close"] == pytest.approx(1008.0 * 0.2)
    assert ex_date["price_adj_factor"] == pytest.approx(1.0)
    assert ex_date["adj_close"] == pytest.approx(202.0)
    assert before["ret_1d"] == pytest.approx(1008.0 / 1010.0 - 1.0)
    assert ex_date["ret_1d"] == pytest.approx(202.0 / 201.6 - 1.0)


def test_bonus_and_dividend_adjustment(etl_run: dict[str, object]) -> None:
    panel = etl_run["panel"]
    beta = panel.filter(pl.col("isin") == BETA_ISIN).sort("trade_date")
    beta_before = beta.filter(pl.col("trade_date") == date(2024, 1, 5)).row(0, named=True)
    assert beta_before["adj_close"] == pytest.approx(515.0 * 0.5)

    alpha = panel.filter(pl.col("isin") == ALPHA_ISIN).sort("trade_date")
    alpha_before_div = alpha.filter(pl.col("trade_date") == date(2024, 1, 10)).row(0, named=True)
    # Ordinary dividends only affect total-return, not price, adjustment.
    assert alpha_before_div["price_adj_factor"] == pytest.approx(1.0)
    assert alpha_before_div["tr_adj_factor"] == pytest.approx((203.0 - 5.0) / 203.0)
    assert alpha_before_div["tr_adj_factor"] < alpha_before_div["price_adj_factor"]


def test_demerger_is_caught_via_implied_factor(etl_run: dict[str, object]) -> None:
    panel = etl_run["panel"]
    curated = Path(str(etl_run["curated"]))
    gamma = panel.filter(
        (pl.col("isin") == GAMMA_ISIN) & (pl.col("trade_date") == date(2024, 1, 10))
    ).row(0, named=True)
    assert gamma["price_adj_factor"] == pytest.approx(1.0)
    assert gamma["adj_close"] == pytest.approx(418.0)

    previous = panel.filter(
        (pl.col("isin") == GAMMA_ISIN) & (pl.col("trade_date") == date(2024, 1, 9))
    ).row(0, named=True)
    assert previous["adj_close"] == pytest.approx(520.0 * 0.8)

    audit = pl.read_csv(curated / "ca_audit_report.csv")
    flagged = audit.filter(pl.col("isin") == GAMMA_ISIN)
    assert flagged.height == 1
    assert flagged["reason"][0] == "missing_ca_row"
    assert flagged["trade_date"][0] == "2024-01-10"
    assert flagged["implied_factor"][0] == pytest.approx(0.8)
    # Announced actions must not be flagged as mismatches.
    assert (
        audit.filter(pl.col("isin") == ALPHA_ISIN)
        .filter(pl.col("reason") == "missing_ca_row")
        .is_empty()
    )

    actions = pl.read_parquet(curated / "corporate_actions.parquet")
    inferred = actions.filter(pl.col("source") == "inferred")
    assert inferred["isin"].to_list() == [GAMMA_ISIN]
    assert inferred["implied_factor"][0] == pytest.approx(0.8)
    assert inferred["applied_price_factor"][0] == pytest.approx(0.8)
    split_row = actions.filter(
        (pl.col("isin") == ALPHA_ISIN) & (pl.col("event_type") == "split")
    ).row(0, named=True)
    assert split_row["ratio"] == pytest.approx(0.2, abs=1e-9)


def test_security_master_stitches_renames(etl_run: dict[str, object]) -> None:
    master = pl.read_parquet(Path(str(etl_run["curated"])) / "security_master.parquet")
    row = master.filter(pl.col("isin") == RENAMED_ISIN).row(0, named=True)
    assert row["latest_symbol"] == "UNITDSPR"
    assert json.loads(row["symbol_history"]) == ["MCDOWELL-N", "UNITDSPR"]
    assert row["first_seen_date"] == date(2024, 1, 1)
    assert row["last_seen_date"] == date(2024, 1, 12)
    assert row["series_seen"] == "EQ"


def test_circuit_lock_mask_excludes_from_tradable(etl_run: dict[str, object]) -> None:
    panel = etl_run["panel"]
    locked = panel.filter(
        (pl.col("isin") == LOCKED_ISIN) & (pl.col("trade_date") == date(2024, 1, 3))
    ).row(0, named=True)
    assert locked["limit_lock_mask"] is True
    assert locked["tradable_mask"] is False
    assert locked["eq_mask"] is True

    next_day = panel.filter(
        (pl.col("isin") == LOCKED_ISIN) & (pl.col("trade_date") == date(2024, 1, 4))
    ).row(0, named=True)
    assert next_day["limit_lock_mask"] is False
    assert next_day["tradable_mask"] is True


def test_liquidity_and_microstructure_features(etl_run: dict[str, object]) -> None:
    panel = etl_run["panel"]
    assert panel["liq_mask"].sum() == panel.height
    assert panel["adv_20d_inr"].null_count() == 0
    assert panel["vol_20d"].null_count() == 0
    spread = panel["spread_proxy_bps"]
    assert spread.null_count() == 0
    assert spread.min() >= 0.0
    assert spread.max() <= 500.0
    assert panel["tradable_mask"].sum() == panel.height - 1


def test_physical_split_isolation(etl_run: dict[str, object]) -> None:
    splits_root = Path(str(etl_run["splits"]))
    train_dir = splits_root / "train_2024-01-01_2024-01-05"
    holdout_dir = splits_root / "holdout_2024-01-08_2024-01-12"
    train = pl.read_parquet(train_dir / "equity_daily.parquet")
    holdout = pl.read_parquet(holdout_dir / "equity_daily.parquet")

    assert train["trade_date"].max() < holdout["trade_date"].min()
    assert train["trade_date"].max() == date(2024, 1, 5)
    assert holdout["trade_date"].min() == date(2024, 1, 8)
    assert (train_dir / "indices_daily.parquet").is_file()

    summary = etl_run["summary"]
    assert isinstance(summary, dict)
    split_summary = summary["splits"]
    assert split_summary["overlap_free"] is True
    assert split_summary["train_max"] == "2024-01-05"
    assert split_summary["holdout_min"] == "2024-01-08"


def test_build_splits_rejects_overlapping_windows(tmp_path: Path) -> None:
    curated = tmp_path / "curated"
    panel = pl.DataFrame(
        {
            "trade_date": [date(2024, 1, 1), date(2024, 1, 10)],
            "isin": ["INE001A01001", "INE001A01001"],
        }
    )
    from stratminer.ingest.etl import write_curated_panel  # local import keeps scope tight

    write_curated_panel(_pad_panel(panel), curated)

    config = _experiment_config().model_copy(
        update={
            "train_start": date(2024, 1, 1),
            "train_end": date(2024, 1, 10),
            "holdout_start": date(2024, 1, 5),
            "holdout_end": date(2024, 1, 12),
        }
    )
    with pytest.raises(ValueError, match="overlap"):
        build_splits(curated, tmp_path / "splits", config)


def _pad_panel(panel: pl.DataFrame) -> pl.DataFrame:
    """Fill the canonical columns with neutral values for split-only tests."""
    columns: dict[str, object] = {}
    for column in EQUITY_PANEL_COLUMNS:
        if column in panel.columns:
            columns[column] = panel[column]
        elif column in {"isin", "symbol", "series"}:
            columns[column] = ["INE001A01001"] * panel.height
        elif column.endswith("_mask"):
            columns[column] = [True] * panel.height
        elif column in {"adj_open", "adj_high", "adj_low", "adj_close", "ret_1d"}:
            columns[column] = [1.0] * panel.height
        else:
            columns[column] = [1.0] * panel.height
    return pl.DataFrame(columns).select(list(EQUITY_PANEL_COLUMNS))


# ---------------------------------------------------------------------------
# ETL: UDiFF-only fallback and raw assembly
# ---------------------------------------------------------------------------


def test_raw_panel_falls_back_to_bhavcopy_without_delivery(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    rows = _stock_rows()
    _write_udiff_zip(
        raw / "nse_udiff_cm" / f"BhavCopy_NSE_CM_0_0_0_{DAYS[0]:%Y%m%d}_F_0000.csv.zip",
        rows,
        DAYS[0],
    )
    panel, stats = build_raw_panel(raw)
    assert stats["dates"] == 1
    assert panel.height == len(STOCK_SPECS)
    assert panel["deliv_qty"].null_count() == panel.height
    assert panel["deliv_per"].null_count() == panel.height


def test_security_master_tolerates_empty_panel() -> None:
    empty = pl.DataFrame(schema={"isin": pl.Utf8, "symbol": pl.Utf8, "trade_date": pl.Date})
    master = build_security_master(empty)
    assert master.is_empty()
    assert "latest_symbol" in master.columns


def test_legacy_day_recovers_isin_from_symbol_map(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    rows = _stock_rows()
    legacy_day = DAYS[0]
    _write_sec_csv(
        raw / "nse_full_bhav" / f"sec_bhavdata_full_{legacy_day:%d%m%Y}.csv",
        rows,
        legacy_day,
    )
    _write_legacy_zip(raw / "nse_legacy_cm" / "cm01JAN2024bhav.csv.zip", rows, legacy_day)
    _write_udiff_zip(
        raw / "nse_udiff_cm" / f"BhavCopy_NSE_CM_0_0_0_{DAYS[1]:%Y%m%d}_F_0000.csv.zip",
        rows,
        DAYS[1],
    )

    panel, _ = build_raw_panel(raw)
    legacy_rows = panel.filter(pl.col("trade_date") == legacy_day)
    udiff_rows = panel.filter(pl.col("trade_date") == DAYS[1])
    assert legacy_rows.height == len(STOCK_SPECS)
    assert legacy_rows["isin"].null_count() == 0
    assert set(legacy_rows["isin"].to_list()) == set(udiff_rows["isin"].to_list())


def test_apply_corporate_actions_without_any_events() -> None:
    raw = pl.DataFrame(
        {
            "trade_date": [DAYS[0], DAYS[1]],
            "isin": [ALPHA_ISIN, ALPHA_ISIN],
            "symbol": ["ALPHA", "ALPHA"],
            "series": ["EQ", "EQ"],
            "open": [100.0, 101.0],
            "high": [102.0, 103.0],
            "low": [99.0, 100.0],
            "close": [100.0, 102.0],
            "prev_close": [100.0, 100.0],
            "volume": [1000.0, 1000.0],
            "turnover_lacs": [1.0, 1.02],
            "deliv_qty": [400.0, 400.0],
            "deliv_per": [40.0, 40.0],
        }
    )
    frame, actions, audit = etl.apply_corporate_actions(raw, None)
    assert frame["price_adj_factor"].to_list() == [1.0, 1.0]
    assert frame["ret_1d"].to_list() == [0.0, pytest.approx(0.02)]
    assert actions.is_empty()
    assert audit.is_empty()


def test_run_etl_summary_is_consistent(etl_run: dict[str, object]) -> None:
    summary = etl_run["summary"]
    assert summary["panel_rows"] == len(DAYS) * len(STOCK_SPECS)
    assert summary["panel_columns"] == 27
    assert summary["security_master_rows"] == len(STOCK_SPECS)
    assert summary["corporate_action_rows"] >= 4
    assert summary["audit_rows"] >= 1
    assert summary["indices_rows"] == 6


def test_etl_module_exposes_public_api() -> None:
    for name in ("run_etl", "compute_features", "apply_corporate_actions", "build_splits"):
        assert callable(getattr(etl, name))


# ---------------------------------------------------------------------------
# India real-world CA quirks: unadjusted prev_close + face-value split ISINs
# ---------------------------------------------------------------------------

IRCTC_OLD_ISIN = "INE335Y01012"
IRCTC_NEW_ISIN = "INE335Y01020"
RELIANCE_ISIN = "INE002A01018"

_SPLIT_DAYS: list[date] = [
    date(2021, 10, 25),
    date(2021, 10, 26),
    date(2021, 10, 27),
    date(2021, 10, 28),  # IRCTC 5:1 split ex-date (NSE leaves prev_close unadjusted)
    date(2021, 10, 29),  # CDSL assigns the post-split ISIN
    date(2021, 11, 1),
]

# (open, high, low, close, prev_close)
_SPLIT_PRICES: list[tuple[float, float, float, float, float]] = [
    (4125.0, 4140.0, 4120.0, 4130.15, 4120.0),
    (4135.0, 4155.0, 4130.0, 4140.0, 4130.15),
    (4145.0, 4150.0, 4125.0, 4130.15, 4140.0),
    (817.0, 920.0, 810.0, 913.5, 4130.15),
    (920.0, 930.0, 910.0, 925.0, 913.5),
    (928.0, 935.0, 922.0, 930.0, 925.0),
]


def _split_scenario_rows() -> list[dict[str, object]]:
    isins = [IRCTC_OLD_ISIN] * 4 + [IRCTC_NEW_ISIN] * 2
    rows: list[dict[str, object]] = []
    for index, day in enumerate(_SPLIT_DAYS):
        open_price, high, low, close, prev_close = _SPLIT_PRICES[index]
        rows.append(
            {
                "trade_date": day,
                "isin": isins[index],
                "symbol": "IRCTC",
                "series": "EQ",
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "prev_close": prev_close,
                "volume": 1_000_000.0,
                "turnover_lacs": 1_000_000.0 * close / 1e5,
                "deliv_qty": 400_000.0,
                "deliv_per": 40.0,
            }
        )
    return rows


def _write_split_scenario_tree(raw_dir: Path) -> Path:
    rows = _split_scenario_rows()
    for index, day in enumerate(_SPLIT_DAYS):
        _write_sec_csv(raw_dir / "nse_full_bhav" / f"sec_bhavdata_full_{day:%d%m%Y}.csv", rows, day)
        # Day 0 is sec-only so the ISIN must be recovered from the nearest date.
        if index > 0:
            _write_udiff_zip(
                raw_dir
                / "nse_udiff_cm"
                / f"BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip",
                rows,
                day,
            )
    return raw_dir


def test_missing_isin_uses_nearest_prior_not_global_last() -> None:
    frame = pl.DataFrame(
        {
            "trade_date": [date(2020, 1, 1), date(2021, 1, 1), date(2022, 1, 1)],
            "isin": ["INE111A01010", None, "INE111A01028"],
            "symbol": ["ABC", "ABC", "ABC"],
            "series": ["EQ", "EQ", "EQ"],
        }
    )
    recovered = etl._recover_missing_isins(frame)
    middle = recovered.filter(pl.col("trade_date") == date(2021, 1, 1)).row(0, named=True)
    assert middle["isin"] == "INE111A01010"


def test_face_value_split_with_unadjusted_prev_close_and_isin_change(tmp_path: Path) -> None:
    raw = _write_split_scenario_tree(tmp_path / "raw")
    panel, _ = build_raw_panel(raw)

    # Both ISINs of the same 9-char prefix are stitched into one continuous line.
    assert panel["isin"].unique().to_list() == [IRCTC_NEW_ISIN]
    assert panel.height == len(_SPLIT_DAYS)

    frame, actions, audit = etl.apply_corporate_actions(panel, None)
    frame = frame.sort("trade_date")
    ex_date = _SPLIT_DAYS[3]
    lag_close = _SPLIT_PRICES[2][3]
    close = _SPLIT_PRICES[3][3]

    ex_row = frame.filter(pl.col("trade_date") == ex_date).row(0, named=True)
    assert ex_row["prev_close"] == pytest.approx(lag_close)  # NSE left it unadjusted
    assert ex_row["price_adj_factor"] == pytest.approx(1.0)
    # True intraday move is ~+10.6%, not a fake -78% crash.
    assert ex_row["ret_1d"] == pytest.approx(close / (lag_close * 0.2) - 1.0)
    assert ex_row["ret_1d"] > 0.05

    before = frame.filter(pl.col("trade_date") == _SPLIT_DAYS[2]).row(0, named=True)
    assert before["price_adj_factor"] == pytest.approx(0.2)
    assert before["adj_close"] == pytest.approx(lag_close * 0.2)
    # adj_close is continuous across the ex-date (no 78% step down).
    assert ex_row["adj_close"] / before["adj_close"] - 1.0 == pytest.approx(ex_row["ret_1d"])

    inferred = actions.filter(pl.col("event_type") == "inferred_split_bonus")
    assert inferred.height == 1
    assert inferred["ex_date"].to_list() == [ex_date]
    assert inferred["applied_price_factor"][0] == pytest.approx(0.2)
    assert inferred["ratio"][0] == pytest.approx(0.2)

    flagged = audit.filter(pl.col("isin") == IRCTC_NEW_ISIN)
    assert flagged.height == 1
    assert flagged["status"][0] == "inferred_from_open_gap"
    assert flagged["ca_factor"][0] == pytest.approx(0.2)


def _raw_panel(rows: list[dict[str, object]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=etl._raw_schema())


def test_one_for_one_bonus_with_unadjusted_prev_close() -> None:
    closes = [2650.0, 2660.0, 2655.7, 1334.35, 1340.0]
    dates = [date(2024, 10, 23) + timedelta(days=offset) for offset in range(5)]
    rows: list[dict[str, object]] = []
    for index, day in enumerate(dates):
        if index == 3:
            open_price, high, low = 1337.0, 1340.0, 1330.0
            prev_close = 2655.7  # unadjusted: RELIANCE 1:1 bonus Ex-date
        else:
            close = closes[index]
            open_price, high, low = close - 2.0, close + 3.0, close - 3.0
            prev_close = closes[index - 1] if index else close - 1.0
        close = closes[index]
        rows.append(
            {
                "trade_date": day,
                "isin": RELIANCE_ISIN,
                "symbol": "RELIANCE",
                "series": "EQ",
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "prev_close": prev_close,
                "volume": 1_000_000.0,
                "turnover_lacs": 1_000_000.0 * close / 1e5,
                "deliv_qty": 400_000.0,
                "deliv_per": 40.0,
            }
        )

    frame, actions, audit = etl.apply_corporate_actions(_raw_panel(rows), None)
    frame = frame.sort("trade_date")
    ex_row = frame.filter(pl.col("trade_date") == dates[3]).row(0, named=True)

    assert ex_row["price_adj_factor"] == pytest.approx(1.0)
    assert ex_row["ret_1d"] == pytest.approx(1334.35 / (2655.7 * 0.5) - 1.0)
    assert abs(ex_row["ret_1d"]) < 0.02  # ~+0.5%, not a fake -50% crash
    assert frame.filter(pl.col("trade_date") == dates[2])["price_adj_factor"][0] == pytest.approx(
        0.5
    )

    inferred = actions.filter(pl.col("event_type") == "inferred_split_bonus")
    assert inferred["applied_price_factor"][0] == pytest.approx(0.5)
    assert audit.filter(pl.col("isin") == RELIANCE_ISIN)["status"][0] == "inferred_from_open_gap"


def test_locked_lower_circuit_is_not_inferred_as_split() -> None:
    dates = [date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)]
    rows = [
        {
            "trade_date": dates[0],
            "isin": "INE005A01005",
            "symbol": "LOCKED",
            "series": "EQ",
            "open": 101.0,
            "high": 102.0,
            "low": 99.0,
            "close": 100.0,
            "prev_close": 99.0,
            "volume": 1000.0,
            "turnover_lacs": 1.0,
            "deliv_qty": 400.0,
            "deliv_per": 40.0,
        },
        {
            "trade_date": dates[1],
            "isin": "INE005A01005",
            "symbol": "LOCKED",
            "series": "EQ",
            "open": 101.0,
            "high": 103.0,
            "low": 100.0,
            "close": 102.0,
            "prev_close": 100.0,
            "volume": 1000.0,
            "turnover_lacs": 1.0,
            "deliv_qty": 400.0,
            "deliv_per": 40.0,
        },
        {
            # Locked lower circuit: no intraday range and volume.
            "trade_date": dates[2],
            "isin": "INE005A01005",
            "symbol": "LOCKED",
            "series": "EQ",
            "open": 71.4,
            "high": 71.4,
            "low": 71.4,
            "close": 71.4,
            "prev_close": 102.0,
            "volume": 0.0,
            "turnover_lacs": 0.0,
            "deliv_qty": 0.0,
            "deliv_per": 0.0,
        },
    ]

    frame, actions, _ = etl.apply_corporate_actions(_raw_panel(rows), None)
    ex_row = frame.filter(pl.col("trade_date") == dates[2]).row(0, named=True)

    assert actions.is_empty()
    assert ex_row["price_adj_factor"] == pytest.approx(1.0)
    assert ex_row["ret_1d"] == pytest.approx(71.4 / 102.0 - 1.0)


def _curated_panel_for_rebasing() -> pl.DataFrame:
    days = [
        date(2024, 1, 1),
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
        date(2024, 1, 5),
        date(2024, 1, 8),
        date(2024, 1, 9),  # holdout bonus ex-date
        date(2024, 1, 10),
        date(2024, 1, 11),
        date(2024, 1, 12),
    ]
    closes = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0]
    # Bonus announced for the holdout window: 0.5 before 2024-01-09, 1.0 after.
    factors = [0.5] * 6 + [1.0] * 4
    scaled = list(zip(closes, factors, strict=True))
    adj_open = [close * factor for close, factor in scaled]
    adj_high = [(close + 1.0) * factor for close, factor in scaled]
    adj_low = [(close - 1.0) * factor for close, factor in scaled]
    adj_close = [close * factor for close, factor in scaled]
    return pl.DataFrame(
        {
            "trade_date": days,
            "isin": [RELIANCE_ISIN] * len(days),
            "symbol": ["RELIANCE"] * len(days),
            "series": ["EQ"] * len(days),
            "open": closes,
            "high": [close + 1.0 for close in closes],
            "low": [close - 1.0 for close in closes],
            "close": closes,
            "prev_close": [closes[0]] + closes[:-1],
            "volume": [1_000_000.0] * len(days),
            "turnover_lacs": [100.0] * len(days),
            "deliv_qty": [400_000.0] * len(days),
            "deliv_per": [40.0] * len(days),
            "price_adj_factor": factors,
            "tr_adj_factor": factors,
            "adj_open": adj_open,
            "adj_high": adj_high,
            "adj_low": adj_low,
            "adj_close": adj_close,
            "ret_1d": [0.0] * len(days),
            "eq_mask": [True] * len(days),
            "liq_mask": [True] * len(days),
            "limit_lock_mask": [False] * len(days),
            "tradable_mask": [True] * len(days),
            "adv_20d_inr": [1e7] * len(days),
            "vol_20d": [0.02] * len(days),
            "spread_proxy_bps": [10.0] * len(days),
        }
    ).select(list(EQUITY_PANEL_COLUMNS))


def test_split_local_factor_rebasing_isolates_holdout_bonus(tmp_path: Path) -> None:
    curated = tmp_path / "curated"
    etl.write_curated_panel(_curated_panel_for_rebasing(), curated)
    config = _experiment_config().model_copy(
        update={
            "train_start": date(2024, 1, 1),
            "train_end": date(2024, 1, 5),
            "holdout_start": date(2024, 1, 8),
            "holdout_end": date(2024, 1, 12),
        }
    )
    build_splits(curated, tmp_path / "splits", config)

    train_dir = tmp_path / "splits" / "train_2024-01-01_2024-01-05"
    train = pl.read_parquet(train_dir / "equity_daily.parquet")
    holdout = pl.read_parquet(
        tmp_path / "splits" / "holdout_2024-01-08_2024-01-12" / "equity_daily.parquet"
    )

    # The train window ends at factor 1.0, so raw and adjusted closes agree.
    assert train["price_adj_factor"].to_list() == pytest.approx([1.0] * 5)
    assert train["adj_close"].to_list() == pytest.approx(train["close"].to_list())
    assert train["adj_open"].to_list() == pytest.approx(train["open"].to_list())

    # The holdout keeps its own pre-bonus scale (factor 0.5 before the ex-date).
    holdout = holdout.sort("trade_date")
    first = holdout.filter(pl.col("trade_date") == date(2024, 1, 8)).row(0, named=True)
    last = holdout.filter(pl.col("trade_date") == date(2024, 1, 12)).row(0, named=True)
    assert first["price_adj_factor"] == pytest.approx(0.5)
    assert first["adj_close"] == pytest.approx(105.0 * 0.5)
    assert last["price_adj_factor"] == pytest.approx(1.0)

