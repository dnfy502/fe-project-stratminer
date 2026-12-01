"""Resumable, throttled downloader for NSE archive files.

The NSE archive endpoints are flaky, aggressively rate limited and occasionally
serve a previous trading day's file for a holiday. This module therefore:

* throttles every request (default one per second),
* skips files that already exist on disk (idempotent, resumable runs),
* retries transient 429/5xx responses with exponential backoff,
* treats 404 as "market holiday" and logs it instead of crashing,
* never issues a ``HEAD`` request (the legacy archive rejects ``HEAD`` but is
  happy with ``GET``), and
* records a JSON manifest of UTC download timestamps.

Everything is injectable (``client``/``transport``/``sleeper``) so the unit
tests run fully offline against ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

__all__ = [
    "UDIFF_START_DATE",
    "DEFAULT_KINDS",
    "DownloadRecord",
    "NseDownloader",
    "build_url",
    "relative_path",
]

#: First date for which NSE publishes the unified (UDiFF) cash bhavcopy.
UDIFF_START_DATE = date(2024, 1, 2)

SEC_BHAV_KIND = "sec_bhavdata_full"
UDIFF_KIND = "udiff_cm"
LEGACY_KIND = "legacy_cm"
INDICES_KIND = "indices"
CA_KIND = "corporate_actions"

DEFAULT_KINDS: tuple[str, ...] = (
    SEC_BHAV_KIND,
    UDIFF_KIND,
    LEGACY_KIND,
    INDICES_KIND,
    CA_KIND,
)

ARCHIVE_ROOT = "https://nsearchives.nseindia.com"
NSE_HOME = "https://www.nseindia.com"
CA_API = "https://www.nseindia.com/api/corporates-corporateActions"

RETRY_STATUS: frozenset[int] = frozenset({429, 500, 502, 503, 504})

BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Connection": "keep-alive",
    "Referer": f"{NSE_HOME}/",
}


@dataclass(frozen=True)
class DownloadRecord:
    """Outcome of a single archive file attempt."""

    kind: str
    trade_date: date | None
    status: str  # downloaded | skipped | holiday | unavailable | not_applicable
    url: str
    path: Path | None = None
    bytes_written: int = 0
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "trade_date": self.trade_date.isoformat() if self.trade_date else None,
            "status": self.status,
            "url": self.url,
            "path": str(self.path) if self.path is not None else None,
            "bytes": self.bytes_written,
            "detail": self.detail,
        }


def _ddmmyyyy(day: date) -> str:
    return day.strftime("%d%m%Y")


def _yyyymmdd(day: date) -> str:
    return day.strftime("%Y%m%d")


def _mon(day: date) -> str:
    return day.strftime("%b").upper()


def build_url(kind: str, day: date) -> str | None:
    """Return the archive URL for ``kind`` on ``day`` (or None if N/A)."""
    if kind == SEC_BHAV_KIND:
        return f"{ARCHIVE_ROOT}/products/content/sec_bhavdata_full_{_ddmmyyyy(day)}.csv"
    if kind == UDIFF_KIND:
        if day < UDIFF_START_DATE:
            return None
        stamp = _yyyymmdd(day)
        return f"{ARCHIVE_ROOT}/content/cm/BhavCopy_NSE_CM_0_0_0_{stamp}_F_0000.csv.zip"
    if kind == LEGACY_KIND:
        if day >= UDIFF_START_DATE:
            return None
        return (
            f"{ARCHIVE_ROOT}/content/historical/EQUITIES/{day:%Y}/{_mon(day)}/"
            f"cm{day:%d}{_mon(day)}{day:%Y}bhav.csv.zip"
        )
    if kind == INDICES_KIND:
        return f"{ARCHIVE_ROOT}/content/indices/ind_close_all_{_ddmmyyyy(day)}.csv"
    if kind == CA_KIND:
        return f"{CA_API}?index=equities&from={day:%d-%m-%Y}&to={day:%d-%m-%Y}"
    raise ValueError(f"unknown download kind: {kind!r}")


def relative_path(kind: str, day: date) -> Path | None:
    """Where an archive file lives beneath ``data/raw``."""
    if kind == SEC_BHAV_KIND:
        return Path("nse_full_bhav") / f"sec_bhavdata_full_{_ddmmyyyy(day)}.csv"
    if kind == UDIFF_KIND:
        if day < UDIFF_START_DATE:
            return None
        stamp = _yyyymmdd(day)
        return Path("nse_udiff_cm") / f"BhavCopy_NSE_CM_0_0_0_{stamp}_F_0000.csv.zip"
    if kind == LEGACY_KIND:
        if day >= UDIFF_START_DATE:
            return None
        return Path("nse_legacy_cm") / f"cm{day:%d}{_mon(day)}{day:%Y}bhav.csv.zip"
    if kind == INDICES_KIND:
        return Path("nse_indices") / f"ind_close_all_{_ddmmyyyy(day)}.csv"
    if kind == CA_KIND:
        return Path("nse_ca_snapshots") / f"ca_{day.isoformat()}_{day.isoformat()}.json"
    raise ValueError(f"unknown download kind: {kind!r}")


class NseDownloader:
    """Throttled, resumable NSE archive downloader.

    Parameters
    ----------
    raw_dir:
        Root of the immutable raw archive (``data/raw``).
    rate_limit_sec:
        Minimum spacing between HTTP requests.
    max_retries:
        Number of retries for transient 429/5xx responses.
    transport / client:
        Inject an ``httpx.MockTransport`` (tests) or a pre-built client.
    sleeper:
        Injection point for the sleep function (tests pass a no-op).
    """

    def __init__(
        self,
        raw_dir: str | Path,
        *,
        rate_limit_sec: float = 1.0,
        max_retries: int = 4,
        backoff_factor: float = 1.6,
        timeout: float = 45.0,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] | None = None,
        manifest_name: str = "download_manifest.json",
    ) -> None:
        if rate_limit_sec < 0:
            raise ValueError("rate_limit_sec must be >= 0")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.raw_dir = Path(raw_dir)
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limit_sec = float(rate_limit_sec)
        self.max_retries = int(max_retries)
        self.backoff_factor = float(backoff_factor)
        self.manifest_path = self.raw_dir / manifest_name
        self._sleeper: Callable[[float], None] = sleeper or time.sleep
        self._owns_client = client is None
        self.client = client or httpx.Client(
            transport=transport,
            headers=BROWSER_HEADERS,
            timeout=timeout,
            follow_redirects=True,
        )
        self._last_request: float | None = None
        self.manifest: dict[str, Any] = self._load_manifest()

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> NseDownloader:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- manifest ----------------------------------------------------------
    def _load_manifest(self) -> dict[str, Any]:
        if self.manifest_path.is_file():
            try:
                payload = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
            if isinstance(payload, dict) and isinstance(payload.get("entries"), dict):
                return payload
        return {"generated_at_utc": _utc_now(), "entries": {}}

    def _save_manifest(self) -> None:
        self.manifest["generated_at_utc"] = _utc_now()
        self._atomic_write(
            self.manifest_path,
            json.dumps(self.manifest, indent=2, sort_keys=True).encode("utf-8"),
        )

    def _record_download(self, rel: Path, url: str, kind: str, size: int) -> None:
        self.manifest.setdefault("entries", {})[rel.as_posix()] = {
            "kind": kind,
            "url": url,
            "downloaded_at_utc": _utc_now(),
            "bytes": size,
        }
        self._save_manifest()

    # -- transport ---------------------------------------------------------
    def _throttle(self) -> None:
        if self.rate_limit_sec <= 0:
            return
        now = time.monotonic()
        if self._last_request is not None:
            wait = self.rate_limit_sec - (now - self._last_request)
            if wait > 0:
                self._sleeper(wait)
        self._last_request = time.monotonic()

    def _get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response | None:
        """GET ``url`` with throttling + backoff. Returns None on 404.

        Note: this deliberately never uses ``HEAD``; the legacy NSE archive
        responds with 403/405 to ``HEAD`` even when the file exists.
        """
        request_headers = dict(BROWSER_HEADERS)
        if headers:
            request_headers.update(headers)
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self.client.get(url, headers=request_headers)
            except httpx.TransportError as exc:  # pragma: no cover - network only
                last_error = exc
                response = None
            if response is not None:
                if response.status_code == 404:
                    return None
                if response.status_code not in RETRY_STATUS:
                    response.raise_for_status()
                    return response
                last_error = httpx.HTTPStatusError(
                    f"HTTP {response.status_code} for {url}",
                    request=response.request,
                    response=response,
                )
            if attempt < self.max_retries:
                delay = self.rate_limit_sec * (self.backoff_factor**attempt)
                self._sleeper(max(delay, 0.0))
        assert last_error is not None
        raise last_error

    # -- files -------------------------------------------------------------
    def _atomic_write(self, path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(payload)
        tmp.replace(path)

    # -- per-day downloads -------------------------------------------------
    def download_date(
        self,
        day: date,
        kind: str,
    ) -> DownloadRecord:
        """Download a single archive item for ``day``."""
        if kind == CA_KIND:
            return self.download_corporate_actions(day, day)
        if day.weekday() >= 5:
            return DownloadRecord(
                kind=kind,
                trade_date=day,
                status="not_applicable",
                url="",
                detail="weekend",
            )
        url = build_url(kind, day)
        rel = relative_path(kind, day)
        if url is None or rel is None:
            return DownloadRecord(
                kind=kind,
                trade_date=day,
                status="not_applicable",
                url="",
                detail=f"{kind} not published for {day.isoformat()}",
            )
        dest = self.raw_dir / rel
        if dest.is_file() and dest.stat().st_size > 0:
            return DownloadRecord(
                kind=kind,
                trade_date=day,
                status="skipped",
                url=url,
                path=dest,
                bytes_written=dest.stat().st_size,
                detail="already on disk",
            )

        response = self._get(url)
        if response is None:
            logger.info(
                "NSE returned 404 for %s (%s); treating as holiday",
                url,
                day.isoformat(),
            )
            return DownloadRecord(
                kind=kind,
                trade_date=day,
                status="holiday",
                url=url,
                detail="404 (market holiday or archive not published)",
            )
        self._atomic_write(dest, response.content)
        self._record_download(rel, url, kind, len(response.content))
        return DownloadRecord(
            kind=kind,
            trade_date=day,
            status="downloaded",
            url=url,
            path=dest,
            bytes_written=len(response.content),
        )

    # -- corporate actions -------------------------------------------------
    def download_corporate_actions(self, start: date, end: date) -> DownloadRecord:
        """Fetch the corporate-actions JSON for an inclusive date range."""
        if end < start:
            raise ValueError("end date must be on or after start date")
        rel = Path("nse_ca_snapshots") / f"ca_{start.isoformat()}_{end.isoformat()}.json"
        url = f"{CA_API}?index=equities&from={start:%d-%m-%Y}&to={end:%d-%m-%Y}"
        dest = self.raw_dir / rel
        if dest.is_file() and dest.stat().st_size > 0:
            return DownloadRecord(
                kind=CA_KIND,
                trade_date=None,
                status="skipped",
                url=url,
                path=dest,
                bytes_written=dest.stat().st_size,
                detail="already on disk",
            )

        # NSE rejects API calls without a session cookie from the homepage.
        try:
            self._get(NSE_HOME)
            response = self._get(
                url,
                headers={
                    "Accept": "application/json, text/plain, */*",
                    "Referer": f"{NSE_HOME}/companies-listing/corporate-filings-actions",
                    "X-Requested-With": "XMLHttpRequest",
                },
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (401, 403):
                logger.warning(
                    "Corporate actions endpoint returned HTTP %s (Akamai/WAF); "
                    "continuing — ETL will use exchange-implied prev_close CA factors.",
                    exc.response.status_code,
                )
                return DownloadRecord(
                    kind=CA_KIND,
                    trade_date=None,
                    status="unavailable",
                    url=url,
                    detail=f"HTTP {exc.response.status_code} (blocked by WAF)",
                )
            raise
        if response is None:
            return DownloadRecord(
                kind=CA_KIND,
                trade_date=None,
                status="holiday",
                url=url,
                detail="404 (no corporate actions for range)",
            )
        payload = response.content
        try:
            parsed = json.loads(payload)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return DownloadRecord(
                kind=CA_KIND,
                trade_date=None,
                status="unavailable",
                url=url,
                detail="response was not valid JSON (likely a bot-check page)",
            )
        self._atomic_write(
            dest,
            json.dumps(parsed, separators=(",", ":")).encode("utf-8"),
        )
        self._record_download(rel, url, CA_KIND, dest.stat().st_size)
        return DownloadRecord(
            kind=CA_KIND,
            trade_date=None,
            status="downloaded",
            url=url,
            path=dest,
            bytes_written=dest.stat().st_size,
        )

    # -- range -------------------------------------------------------------
    def download_range(
        self,
        start: date,
        end: date,
        kinds: Iterable[str] = DEFAULT_KINDS,
    ) -> list[DownloadRecord]:
        """Download every requested archive between ``start`` and ``end``."""
        if end < start:
            raise ValueError("end date must be on or after start date")
        requested = tuple(dict.fromkeys(kinds))
        unknown = sorted(set(requested) - set(DEFAULT_KINDS))
        if unknown:
            raise ValueError(f"unknown download kinds: {unknown}")

        records: list[DownloadRecord] = []
        per_day = [kind for kind in requested if kind != CA_KIND]
        day = start
        while day <= end:
            if day.weekday() < 5:
                for kind in per_day:
                    records.append(self.download_date(day, kind))
            day += timedelta(days=1)
        if CA_KIND in requested:
            records.append(self.download_corporate_actions(start, end))
        self._save_manifest()
        return records

    def summary(self, records: Sequence[DownloadRecord]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in records:
            counts[record.status] = counts.get(record.status, 0) + 1
        return counts


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
