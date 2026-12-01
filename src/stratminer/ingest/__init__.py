"""Wave 2A: data ingestion, Zerodha backfill and the raw -> curated ETL."""

from __future__ import annotations

from .etl import (
    RAW_PANEL_COLUMNS,
    apply_corporate_actions,
    build_raw_panel,
    build_security_master,
    build_splits,
    compute_features,
    connect_duckdb,
    load_corporate_actions,
    load_curated_indices,
    load_curated_panel,
    parse_corporate_actions_subject,
    parse_indices_csv,
    parse_legacy_cm_zip,
    parse_sec_bhavdata_full,
    parse_udiff_cm_zip,
    run_etl,
    write_curated_panel,
)
from .kite_adapter import (
    CHUNK_DAYS,
    compute_date_chunks,
    download_equity_backfill,
    fetch_instrument_history,
    get_kite_client,
    is_kite_configured,
)
from .nse_downloader import (
    DEFAULT_KINDS,
    UDIFF_START_DATE,
    DownloadRecord,
    NseDownloader,
)

__all__ = [
    "RAW_PANEL_COLUMNS",
    "DEFAULT_KINDS",
    "UDIFF_START_DATE",
    "DownloadRecord",
    "NseDownloader",
    "CHUNK_DAYS",
    "apply_corporate_actions",
    "build_raw_panel",
    "build_security_master",
    "build_splits",
    "compute_date_chunks",
    "compute_features",
    "connect_duckdb",
    "download_equity_backfill",
    "fetch_instrument_history",
    "get_kite_client",
    "is_kite_configured",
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
