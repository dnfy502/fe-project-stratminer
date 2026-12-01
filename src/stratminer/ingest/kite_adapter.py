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

import base64
import hashlib
import hmac
import json
import os
import re
import struct
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
import polars as pl

__all__ = [
    "CHUNK_DAYS",
    "DEFAULT_INTERVAL",
    "DEFAULT_TOKEN_CACHE_FILENAME",
    "IST_TZ",
    "KITE_ACCESS_TOKEN_ENV",
    "KITE_API_KEY_ENV",
    "KITE_API_SECRET_ENV",
    "KITE_PASSWORD_ENV",
    "KITE_TOTP_KEY_ENV",
    "KITE_USERNAME_ENV",
    "MAX_REQUESTS_PER_SECOND",
    "authenticate_kite",
    "compute_date_chunks",
    "compute_totp",
    "default_token_cache_path",
    "download_equity_backfill",
    "fetch_instrument_history",
    "fetch_nse_instrument_tokens",
    "get_kite_client",
    "is_kite_auto_login_configured",
    "is_kite_configured",
    "ist_trading_date",
]

KITE_API_KEY_ENV = "KITE_API_KEY"
KITE_ACCESS_TOKEN_ENV = "KITE_ACCESS_TOKEN"
KITE_USERNAME_ENV = "KITE_USERNAME"
KITE_PASSWORD_ENV = "KITE_PASSWORD"
KITE_TOTP_KEY_ENV = "KITE_TOTP_KEY"
KITE_API_SECRET_ENV = "KITE_API_SECRET"

#: Default per-user token cache, written with ``0600`` permissions.
DEFAULT_TOKEN_CACHE_FILENAME = ".kite_token_cache.json"

#: India Standard Time. Kite access tokens expire around 06:00 IST, so the
#: "trading date" label rolls back a calendar day before that boundary.
IST_TZ = timezone(timedelta(hours=5, minutes=30))

_KITE_LOGIN_API = "https://kite.zerodha.com/api/login"
_KITE_TWOFA_API = "https://kite.zerodha.com/api/twofa"
_REQUEST_TOKEN_RE = re.compile(r"request_token=([A-Za-z0-9_-]+)")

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
# TOTP / trading-date helpers (pure stdlib, zero external TOTP dependency)
# ---------------------------------------------------------------------------


def _b32_secret_bytes(secret_b32: str) -> bytes:
    cleaned = "".join(str(secret_b32).split()).upper()
    if not cleaned:
        raise ValueError("TOTP secret is empty")
    padding = (-len(cleaned)) % 8
    try:
        return base64.b32decode(cleaned + "=" * padding, casefold=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("TOTP secret is not valid base32") from exc


def compute_totp(
    secret_b32: str,
    *,
    for_time: int | None = None,
    step: int = 30,
    digits: int = 6,
) -> str:
    """RFC 6238 TOTP (HMAC-SHA1) implemented with the standard library only.

    Args:
        secret_b32: Base32 shared secret; whitespace and missing ``=`` padding
            are tolerated.
        for_time: Unix timestamp used for the counter. Defaults to now.
        step: Time step in seconds (30 is the Kite/Zerodha default).
        digits: Number of digits to emit (6 by default, 8 for RFC test vectors).

    Returns:
        The zero-padded TOTP code as a string.
    """

    if step <= 0:
        raise ValueError("step must be positive")
    if not 6 <= int(digits) <= 10:
        raise ValueError("digits must be between 6 and 10")

    key = _b32_secret_bytes(secret_b32)
    counter = int((time.time() if for_time is None else for_time) // int(step))
    message = struct.pack(">Q", counter)
    digest = hmac.new(key, message, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    truncated = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    code = truncated % (10 ** int(digits))
    return str(code).zfill(int(digits))


def ist_trading_date(now_utc: datetime | None = None) -> str:
    """Return ``YYYY-MM-DD`` for the current IST trading session.

    Kite access tokens expire around 06:00 IST, so between midnight and 06:00
    IST the still-valid token belongs to the *previous* calendar day. Rolling
    the label back one day keeps a single token usable across that boundary
    instead of forcing a fresh TOTP login every midnight.
    """

    now = now_utc if now_utc is not None else datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    ist = now.astimezone(IST_TZ)
    session = ist.date()
    if ist.hour < 6:
        session -= timedelta(days=1)
    return session.isoformat()


# ---------------------------------------------------------------------------
# Configuration helpers
# ---------------------------------------------------------------------------


def _env_value(env: Mapping[str, str], key: str) -> str:
    return str(env.get(key, "")).strip()


def is_kite_auto_login_configured(environ: Mapping[str, str] | None = None) -> bool:
    """True when every credential needed for a TOTP auto-login is present."""

    env = environ if environ is not None else os.environ
    return all(
        _env_value(env, key)
        for key in (
            KITE_USERNAME_ENV,
            KITE_PASSWORD_ENV,
            KITE_TOTP_KEY_ENV,
            KITE_API_KEY_ENV,
            KITE_API_SECRET_ENV,
        )
    )


def is_kite_configured(
    environ: Mapping[str, str] | None = None,
) -> bool:
    """True when Kite can authenticate: a token pair or full auto-login creds."""

    env = environ if environ is not None else os.environ
    has_token = bool(_env_value(env, KITE_API_KEY_ENV)) and bool(
        _env_value(env, KITE_ACCESS_TOKEN_ENV)
    )
    return has_token or is_kite_auto_login_configured(env)


def default_token_cache_path(root: Path | None = None) -> Path:
    """Return the default token cache location (``<root>/.kite_token_cache.json``)."""

    from ..config import get_project_root

    return Path(root if root is not None else get_project_root()) / DEFAULT_TOKEN_CACHE_FILENAME


# ---------------------------------------------------------------------------
# OAuth / TOTP auto-login
# ---------------------------------------------------------------------------


def _read_token_cache(path: Path, expected_api_key: str) -> tuple[str, str] | None:
    """Return ``(api_key, access_token)`` from a still-valid cache file."""

    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    if str(payload.get("trading_date", "")) != ist_trading_date():
        return None
    api_key = str(payload.get("api_key", "")).strip()
    token = str(payload.get("access_token", "")).strip()
    if not api_key or not token:
        return None
    if expected_api_key and api_key != expected_api_key:
        return None
    return api_key, token


def _write_token_cache(path: Path, api_key: str, access_token: str) -> None:
    """Atomically write the token cache with ``0600`` permissions."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "trading_date": ist_trading_date(),
        "api_key": api_key,
        "access_token": access_token,
    }
    descriptor, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=target.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _token_from_text(text: str | None) -> str | None:
    if not text:
        return None
    match = _REQUEST_TOKEN_RE.search(str(text))
    return match.group(1) if match else None


def _token_from_url(url: str) -> str | None:
    query = parse_qs(urlparse(str(url)).query)
    values = query.get("request_token")
    if values:
        return str(values[0])
    return _token_from_text(url)


def _warm_login_cookies(client: httpx.Client, login_url: str, max_hops: int = 5) -> None:
    """Follow initial kite.zerodha.com redirects to seed the session cookies."""

    url = login_url
    for _ in range(max_hops):
        response = client.get(url)
        location = response.headers.get("location", "")
        if not (response.is_redirect and location):
            return
        next_url = urljoin(str(response.url), location)
        if urlparse(next_url).netloc.lower() not in {"kite.zerodha.com", "kite.trade"}:
            return
        url = next_url


def _post_kite_api(client: httpx.Client, url: str, form: dict[str, str]) -> dict[str, Any]:
    response = client.post(url, data=form)
    if response.status_code != 200:
        raise RuntimeError(f"Kite authentication endpoint returned HTTP {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("Kite authentication endpoint returned non-JSON payload") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("Kite authentication endpoint returned an unexpected payload")
    status = str(payload.get("status", "")).strip().lower()
    if status and status != "success":
        message = str(payload.get("message", "")).strip()
        raise RuntimeError(
            "Kite authentication was rejected"
            + (f": {message}" if message else "")
        )
    return payload


def _exchange_request_token(client: httpx.Client, login_url: str, max_hops: int = 8) -> str:
    """Follow the post-2FA redirect chain, stopping *before* the redirect URI.

    The registered Kite redirect URI is frequently ``http://127.0.0.1`` or a
    host that is unreachable from a server. The ``request_token`` is present in
    the very first ``Location`` header, so we extract it there and never try to
    connect to the final destination.
    """

    url = login_url
    token = _token_from_url(url)
    if token:
        return token

    for _ in range(max_hops):
        response = client.get(url)
        token = _token_from_url(str(response.url))
        if token:
            return token

        location = response.headers.get("location", "")
        token = _token_from_url(location)
        if token:
            return token

        if not (response.is_redirect and location):
            break
        url = urljoin(str(response.url), location)

    token = _token_from_text(getattr(response, "text", ""))
    if token:
        return token
    raise RuntimeError("Kite login did not return a request_token in the redirect chain")


def _kite_connect_class() -> Any:
    try:  # pragma: no cover - depends on optional dependency
        from kiteconnect import KiteConnect
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ImportError(
            "kiteconnect is not installed; run `uv sync --extra kite` "
            "or `pip install stratminer[kite]`."
        ) from exc
    return KiteConnect


def authenticate_kite(
    *,
    environ: Mapping[str, str] | None = None,
    cache_path: Path | None = None,
    force_refresh: bool = False,
    http_client: httpx.Client | None = None,
    kite_factory: Callable[[str], Any] | None = None,
) -> tuple[str, str]:
    """Return ``(api_key, access_token)`` using env, cache, or fresh TOTP login.

    Secrets are never logged. The precedence is:

    1. ``KITE_API_KEY`` + ``KITE_ACCESS_TOKEN`` in the environment;
    2. a still-valid ``cache_path`` entry for today's IST trading date;
    3. a fresh Kite OAuth login using ``KITE_USERNAME`` / ``KITE_PASSWORD`` /
       ``KITE_TOTP_KEY`` / ``KITE_API_SECRET``, optionally cached.

    Raises ``RuntimeError`` with a non-secret message when credentials are
    missing or the login fails.
    """

    env = environ if environ is not None else os.environ
    env_key = _env_value(env, KITE_API_KEY_ENV)
    env_token = _env_value(env, KITE_ACCESS_TOKEN_ENV)

    if not force_refresh:
        if env_key and env_token:
            return env_key, env_token
        if cache_path is not None and env_key:
            cached = _read_token_cache(Path(cache_path), env_key)
            if cached is not None:
                return cached

    if not is_kite_auto_login_configured(env):
        raise RuntimeError(
            "Kite auto-login is not configured: set KITE_USERNAME, KITE_PASSWORD, "
            "KITE_TOTP_KEY, KITE_API_KEY and KITE_API_SECRET (or provide "
            "KITE_API_KEY + KITE_ACCESS_TOKEN)."
        )

    api_key = _env_value(env, KITE_API_KEY_ENV)
    username = _env_value(env, KITE_USERNAME_ENV)
    password = _env_value(env, KITE_PASSWORD_ENV)
    totp_key = _env_value(env, KITE_TOTP_KEY_ENV)
    api_secret = _env_value(env, KITE_API_SECRET_ENV)

    owned_client = http_client is None
    client = http_client if http_client is not None else httpx.Client(
        follow_redirects=False, timeout=30.0
    )
    try:
        factory = kite_factory or _kite_connect_class()
        kite = factory(api_key)
        login_url = str(kite.login_url())

        # 1. Seed cookies from the login page (bounded, kite.zerodha.com only).
        _warm_login_cookies(client, login_url)

        # 2. Password login -> request_id.
        login_payload = _post_kite_api(
            client,
            _KITE_LOGIN_API,
            {"user_id": username, "password": password},
        )
        data = login_payload.get("data") or {}
        request_id = str(data.get("request_id", "")).strip() if isinstance(data, dict) else ""
        if not request_id:
            raise RuntimeError("Kite login response did not include a request_id")

        # 3. TOTP second factor. skip_session avoids an extra browser step.
        _post_kite_api(
            client,
            _KITE_TWOFA_API,
            {
                "user_id": username,
                "request_id": request_id,
                "twofa_value": compute_totp(totp_key),
                "twofa_type": "totp",
                "skip_session": "true",
            },
        )

        # 4. Re-hit the login URL and read request_token from the redirect chain.
        request_token = _exchange_request_token(client, login_url)

        # 5. Exchange the request token for a real access token.
        session_data = kite.generate_session(request_token, api_secret=api_secret)
        access_token = ""
        if isinstance(session_data, dict):
            access_token = str(session_data.get("access_token", "")).strip()
        if not access_token:
            raise RuntimeError("Kite session response did not include an access token")
    finally:
        if owned_client:
            client.close()

    if cache_path is not None:
        _write_token_cache(Path(cache_path), api_key, access_token)
    return api_key, access_token


def get_kite_client(
    api_key: str | None = None,
    access_token: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    cache_path: Path | None = None,
    force_refresh: bool = False,
    http_client: httpx.Client | None = None,
    kite_factory: Callable[[str], Any] | None = None,
) -> Any:
    """Build a logged-in ``KiteConnect`` client.

    When no token is supplied (or found in ``KITE_ACCESS_TOKEN``) but full
    auto-login credentials are configured, :func:`authenticate_kite` is called
    automatically and the result is optionally cached at ``cache_path``.

    Raises ``RuntimeError`` when credentials are missing and ``ImportError``
    when ``kiteconnect`` is not installed.
    """

    env = environ if environ is not None else os.environ
    key = (api_key or _env_value(env, KITE_API_KEY_ENV)).strip()
    token = (access_token or _env_value(env, KITE_ACCESS_TOKEN_ENV)).strip()

    if (not key or not token) and is_kite_auto_login_configured(env):
        key, token = authenticate_kite(
            environ=env,
            cache_path=cache_path,
            force_refresh=force_refresh,
            http_client=http_client,
            kite_factory=kite_factory,
        )

    if not key or not token:
        raise RuntimeError(
            "Kite Connect is not configured: set KITE_API_KEY and KITE_ACCESS_TOKEN, "
            "or the full KITE_USERNAME/KITE_PASSWORD/KITE_TOTP_KEY/KITE_API_SECRET "
            "auto-login set (or pass api_key/access_token explicitly)."
        )
    factory = kite_factory or _kite_connect_class()
    kite = factory(key)
    kite.set_access_token(token)
    return kite


def fetch_nse_instrument_tokens(
    kite_client: Any,
    symbols: Iterable[str] | None = None,
) -> dict[str, int]:
    """Map NSE equity ``tradingsymbol`` -> numeric ``instrument_token``.

    ``symbols`` filters the (large) NSE instrument dump when supplied. Both the
    ``instrument_type == "EQ"`` and ``segment == "NSE"`` shapes are accepted,
    matching the Kite instrument master.
    """

    wanted: set[str] | None = None
    if symbols is not None:
        wanted = {str(symbol).strip().upper() for symbol in symbols if str(symbol).strip()}

    instruments = kite_client.instruments("NSE") or []
    tokens: dict[str, int] = {}
    for instrument in instruments:
        if not isinstance(instrument, dict):
            continue
        instrument_type = str(instrument.get("instrument_type", "")).strip().upper()
        segment = str(instrument.get("segment", "")).strip().upper()
        if instrument_type != "EQ" and segment != "NSE":
            continue
        symbol = str(instrument.get("tradingsymbol", "")).strip().upper()
        token = instrument.get("instrument_token")
        if not symbol or token is None:
            continue
        if wanted is not None and symbol not in wanted:
            continue
        try:
            tokens[symbol] = int(token)
        except (TypeError, ValueError):
            continue
    return tokens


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
