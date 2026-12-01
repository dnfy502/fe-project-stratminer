"""Deflated / probabilistic Sharpe ratio statistics.

Implements the Bailey & López de Prado (2012, 2014) machinery used to decide
whether the best strategy found by a miner is anything beyond the expected
maximum of many zero-skill trials:

* :func:`probabilistic_sharpe_ratio` -- PSR, accounting for skew and fat tails.
* :func:`expected_max_sharpe` -- expected maximum of ``n_eff`` iid trial SRs.
* :func:`deflated_sharpe_ratio` -- DSR, PSR evaluated against that maximum.
* :func:`minimum_backtest_length` -- MinBTL in years.
* :func:`onc_effective_trials` -- López de Prado & Lewis (2019) ONC estimator
  for the effective number of independent trials.

All Sharpe ratios are in *per-period* units inside the statistics; annualized
values are only used at the result-container boundary.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict
from scipy.stats import kurtosis as _scipy_kurtosis
from scipy.stats import norm
from scipy.stats import skew as _scipy_skew
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_samples

# Euler-Mascheroni constant used by the expected-maximum approximation.
GAMMA = 0.5772156649015329

_EPS = 1e-12


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------


class DSRResult(BaseModel):
    """Outcome of a deflated Sharpe ratio test."""

    model_config = ConfigDict(extra="forbid")

    dsr: float
    psr: float
    observed_sr_ann: float
    expected_max_sr_ann: float
    n_eff: float
    skew: float
    kurtosis: float
    n_obs: int


class ONCResult(BaseModel):
    """Outcome of the optimal-number-of-clusters effective-trial estimate."""

    model_config = ConfigDict(extra="forbid")

    n_eff: float
    n_raw_trials: int
    participation_ratio: float
    cluster_labels: list[int]
    silhouette_score: float
    quality_score: float


# ---------------------------------------------------------------------------
# Sharpe helpers
# ---------------------------------------------------------------------------


def _as_returns(returns: Any) -> np.ndarray:
    arr = np.asarray(returns, dtype=float).ravel()
    return arr[np.isfinite(arr)]


def non_annualized_sharpe(returns: np.ndarray) -> float:
    """Per-period Sharpe ratio (sample standard deviation, ``ddof=1``)."""
    arr = _as_returns(returns)
    if arr.size < 2:
        return 0.0
    std = float(np.std(arr, ddof=1))
    if std <= _EPS:
        return 0.0
    return float(np.mean(arr) / std)


def annualized_sharpe(returns: np.ndarray, periods_per_year: int = 252) -> float:
    """Annualized Sharpe ratio assuming iid returns."""
    if periods_per_year <= 0:
        raise ValueError("periods_per_year must be positive")
    return float(non_annualized_sharpe(returns) * math.sqrt(periods_per_year))


def _moment_stats(returns: np.ndarray) -> tuple[float, float]:
    """Bias-corrected skew and Pearson kurtosis (``fisher=False``)."""
    arr = _as_returns(returns)
    if arr.size < 4 or float(np.std(arr)) <= _EPS:
        return 0.0, 3.0
    skew = float(_scipy_skew(arr, bias=False))
    kurt = float(_scipy_kurtosis(arr, fisher=False, bias=False))
    if not np.isfinite(skew):
        skew = 0.0
    if not np.isfinite(kurt) or kurt <= 0.0:
        kurt = 3.0
    return skew, kurt


def probabilistic_sharpe_ratio(returns: np.ndarray, sr_benchmark: float = 0.0) -> float:
    """PSR: probability the true per-period SR exceeds ``sr_benchmark``.

    Exact Bailey & López de Prado (2014) formula, evaluated in per-period units::

        z = (sr - sr_benchmark) * sqrt(T - 1)
            / sqrt(1 - skew * sr + ((kurt - 1) / 4) * sr**2)

    ``sr`` and ``sr_benchmark`` are per-period Sharpe ratios and ``kurt`` is the
    Pearson (non-excess) kurtosis.
    """
    arr = _as_returns(returns)
    n_obs = int(arr.size)
    if n_obs < 2:
        return 0.0
    sr = non_annualized_sharpe(arr)
    skew, kurt = _moment_stats(arr)
    variance_term = 1.0 - skew * sr + ((kurt - 1.0) / 4.0) * sr * sr
    denom = math.sqrt(max(variance_term, _EPS))
    z = (sr - float(sr_benchmark)) * math.sqrt(n_obs - 1) / denom
    return float(norm.cdf(z))


def expected_max_sharpe(n_eff: float, sr_var: float, sr_mean: float = 0.0) -> float:
    """Expected maximum of ``n_eff`` iid trial Sharpe ratios.

    Uses the standard extreme-value approximation with the Euler-Mascheroni
    correction. ``sr_var`` is the cross-trial variance of the per-period Sharpe
    ratio estimator.
    """
    if not np.isfinite(n_eff) or n_eff <= 1.0 or sr_var <= 0.0 or not np.isfinite(sr_var):
        return float(sr_mean)
    z1 = norm.ppf(1.0 - 1.0 / n_eff)
    z2 = norm.ppf(1.0 - 1.0 / (n_eff * math.e))
    return float(sr_mean + math.sqrt(sr_var) * ((1.0 - GAMMA) * z1 + GAMMA * z2))


def _trial_sharpe_variance(trial_returns_matrix: np.ndarray) -> float:
    """Variance of per-period Sharpe ratios across trial columns."""
    mat = np.asarray(trial_returns_matrix, dtype=float)
    if mat.ndim == 1:
        mat = mat[:, None]
    if mat.ndim != 2:
        raise ValueError("trial_returns_matrix must be 2-D (T, N)")
    n_obs = mat.shape[0]
    if n_obs < 2 or mat.shape[1] < 2:
        return 0.0
    srs = np.array([non_annualized_sharpe(mat[:, j]) for j in range(mat.shape[1])])
    srs = srs[np.isfinite(srs)]
    if srs.size < 2:
        return 0.0
    return float(np.var(srs, ddof=1))


def deflated_sharpe_ratio(
    returns: np.ndarray,
    n_eff: float,
    *,
    trial_returns_matrix: np.ndarray | None = None,
    sr_var: float | None = None,
    periods_per_year: int = 252,
) -> DSRResult:
    """Deflated Sharpe ratio for the best strategy out of ``n_eff`` trials.

    The benchmark is the expected maximum spurious per-period Sharpe ratio. If
    ``trial_returns_matrix`` is supplied the cross-trial SR variance is measured
    from it; otherwise ``sr_var`` is used, and failing both the theoretical
    zero-mean iid variance ``1 / (T - 1)`` is assumed.
    """
    arr = _as_returns(returns)
    n_obs = int(arr.size)
    if n_obs < 2:
        raise ValueError("deflated_sharpe_ratio requires at least two observations")

    if trial_returns_matrix is not None:
        variance = _trial_sharpe_variance(trial_returns_matrix)
    elif sr_var is not None:
        variance = float(sr_var)
    else:
        variance = 1.0 / (n_obs - 1)

    sr_star = expected_max_sharpe(float(n_eff), variance, sr_mean=0.0)
    psr = probabilistic_sharpe_ratio(arr, sr_benchmark=0.0)
    dsr = probabilistic_sharpe_ratio(arr, sr_benchmark=sr_star)
    skew, kurt = _moment_stats(arr)
    scale = math.sqrt(periods_per_year)

    return DSRResult(
        dsr=float(dsr),
        psr=float(psr),
        observed_sr_ann=float(non_annualized_sharpe(arr) * scale),
        expected_max_sr_ann=float(sr_star * scale),
        n_eff=float(n_eff),
        skew=float(skew),
        kurtosis=float(kurt),
        n_obs=n_obs,
    )


def minimum_backtest_length(
    target_sr_ann: float,
    n_eff: float,
    *,
    skew: float = 0.0,
    kurtosis: float = 3.0,
    periods_per_year: int = 252,
) -> float:
    """Minimum backtest length in **years** to avoid a false discovery.

    Solves ``target_sr_ann = E[max SR] / sqrt(years)`` while inflating the SR
    estimator variance for non-normal returns. Returns ``inf`` for a
    non-positive target and ``0.0`` when there is no multiple-testing burden.
    """
    if target_sr_ann <= 0.0 or not np.isfinite(target_sr_ann):
        return float("inf")
    if not np.isfinite(n_eff) or n_eff <= 1.0:
        return 0.0

    expected_max_unit = expected_max_sharpe(float(n_eff), 1.0, sr_mean=0.0)
    per_period_sr = float(target_sr_ann) / math.sqrt(periods_per_year)
    variance_factor = 1.0 - float(skew) * per_period_sr + (
        (float(kurtosis) - 1.0) / 4.0
    ) * per_period_sr * per_period_sr
    variance_factor = max(variance_factor, _EPS)
    years = (expected_max_unit**2) * variance_factor / (float(target_sr_ann) ** 2)
    return float(max(years, 0.0))


# ---------------------------------------------------------------------------
# Optimal number of clusters (effective trials)
# ---------------------------------------------------------------------------


def _participation_ratio(corr: np.ndarray) -> float:
    eigvals = np.linalg.eigvalsh(corr)
    eigvals = eigvals[eigvals > 0.0]
    if eigvals.size == 0:
        return 1.0
    denom = float(np.sum(eigvals**2))
    if denom <= _EPS:
        return 1.0
    return float(float(np.sum(eigvals)) ** 2 / denom)


def _cluster_quality(labels: np.ndarray, dist: np.ndarray) -> tuple[float, float, float]:
    """Return ``(quality, mean_silhouette, best_score)`` for one labeling."""
    unique = np.unique(labels)
    if unique.size < 2 or unique.size >= labels.size:
        return float("-inf"), 0.0, 0.0
    samples = silhouette_samples(dist, labels, metric="precomputed")
    mean_s = float(np.mean(samples))
    std_s = float(np.std(samples))
    if std_s < 1e-6:
        quality = mean_s
    else:
        quality = mean_s / std_s
    return float(quality), mean_s, 0.0


def onc_effective_trials(
    return_matrix: np.ndarray,
    *,
    max_clusters: int | None = None,
    n_init: int = 10,
    random_state: int = 42,
) -> ONCResult:
    """Estimate the effective number of independent trials via ONC.

    Strategies that are near-duplicates (highly correlated return columns) do
    not count as independent trials. The estimator clusters strategies in
    correlation-distance space, picks ``k`` by a mean/std silhouette quality
    score, and cross-checks with the eigenvalue participation ratio.

    A participation ratio near ``k`` confirms that ``k`` factors explain the
    cross-section, which is why it is reported alongside ``n_eff``.
    """
    mat = np.asarray(return_matrix, dtype=float)
    if mat.ndim == 1:
        mat = mat[:, None]
    if mat.ndim != 2:
        raise ValueError("return_matrix must be 2-D (T, N)")

    n_raw_trials = int(mat.shape[1])
    if n_raw_trials == 0:
        return ONCResult(
            n_eff=1.0,
            n_raw_trials=0,
            participation_ratio=1.0,
            cluster_labels=[],
            silhouette_score=0.0,
            quality_score=0.0,
        )

    # Drop degenerate (zero-variance / non-finite) columns.
    finite_cols = np.all(np.isfinite(mat), axis=0)
    mat = mat[:, finite_cols]
    if mat.shape[1] == 0:
        return ONCResult(
            n_eff=1.0,
            n_raw_trials=n_raw_trials,
            participation_ratio=1.0,
            cluster_labels=[0] * n_raw_trials,
            silhouette_score=0.0,
            quality_score=0.0,
        )
    stds = np.std(mat, axis=0, ddof=1) if mat.shape[0] > 1 else np.zeros(mat.shape[1])
    keep = stds > _EPS
    mat = mat[:, keep]
    n = int(mat.shape[1])
    if n == 0:
        return ONCResult(
            n_eff=1.0,
            n_raw_trials=n_raw_trials,
            participation_ratio=1.0,
            cluster_labels=[0] * n_raw_trials,
            silhouette_score=0.0,
            quality_score=0.0,
        )

    if n <= 1:
        return ONCResult(
            n_eff=float(max(n, 1)),
            n_raw_trials=n_raw_trials,
            participation_ratio=1.0,
            cluster_labels=[0] * n,
            silhouette_score=0.0,
            quality_score=0.0,
        )

    corr = np.corrcoef(mat, rowvar=False)
    corr = np.atleast_2d(corr)
    corr = np.nan_to_num(corr, nan=0.0, posinf=1.0, neginf=-1.0)
    corr = np.clip(corr, -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)
    pr = _participation_ratio(corr)

    if n == 2:
        high_corr = float(corr[0, 1]) > 0.9
        n_eff = 1.0 if high_corr else 2.0
        labels = [0, 0] if high_corr else [0, 1]
        return ONCResult(
            n_eff=n_eff,
            n_raw_trials=n_raw_trials,
            participation_ratio=pr,
            cluster_labels=labels,
            silhouette_score=1.0 if not high_corr else 1.0,
            quality_score=1.0,
        )

    upper = corr[np.triu_indices(n, k=1)]
    mean_offdiag_corr = float(np.mean(upper)) if upper.size else 0.0
    if mean_offdiag_corr > 0.95:
        return ONCResult(
            n_eff=1.0,
            n_raw_trials=n_raw_trials,
            participation_ratio=pr,
            cluster_labels=[0] * n,
            silhouette_score=0.0,
            quality_score=0.0,
        )

    dist = np.sqrt(np.clip(0.5 * (1.0 - corr), 0.0, 1.0))
    np.fill_diagonal(dist, 0.0)

    if max_clusters is not None:
        upper_k = int(max_clusters)
    else:
        upper_k = min(n - 1, 30)
    upper_k = min(upper_k, n - 1)
    if upper_k < 2:
        return ONCResult(
            n_eff=float(max(n, 1)),
            n_raw_trials=n_raw_trials,
            participation_ratio=pr,
            cluster_labels=[0] * n,
            silhouette_score=0.0,
            quality_score=0.0,
        )

    best_k = 1
    best_labels = np.zeros(n, dtype=int)
    best_quality = float("-inf")
    best_mean_sil = 0.0
    best_quality_score = 0.0

    for k in range(2, upper_k + 1):
        try:
            model = KMeans(n_clusters=k, n_init=n_init, random_state=random_state)
            labels = model.fit_predict(dist)
        except Exception:  # pragma: no cover - defensive against degenerate input
            continue
        quality, mean_s, _ = _cluster_quality(labels, dist)
        if np.isfinite(quality) and quality > best_quality:
            best_quality = quality
            best_k = k
            best_labels = labels
            best_mean_sil = mean_s
            best_quality_score = quality

    if best_k <= 1:
        # No informative split: fall back to the spectral estimate, but never
        # claim more independent trials than raw columns.
        fallback = float(min(max(round(pr), 1), n))
        labels = np.zeros(n, dtype=int)
        return ONCResult(
            n_eff=fallback,
            n_raw_trials=n_raw_trials,
            participation_ratio=pr,
            cluster_labels=labels.tolist(),
            silhouette_score=0.0,
            quality_score=0.0,
        )

    if best_mean_sil < 0.05:
        # KMeans always returns *some* partition; a near-zero silhouette means
        # the columns have no genuine cluster structure (e.g. independent noise)
        # and should all count as separate trials. The participation ratio is a
        # better spectral estimate in that regime.
        fallback = float(min(max(round(pr), 1), n))
        return ONCResult(
            n_eff=fallback,
            n_raw_trials=n_raw_trials,
            participation_ratio=pr,
            cluster_labels=best_labels.tolist(),
            silhouette_score=float(best_mean_sil),
            quality_score=float(best_quality_score),
        )

    return ONCResult(
        n_eff=float(best_k),
        n_raw_trials=n_raw_trials,
        participation_ratio=pr,
        cluster_labels=best_labels.tolist(),
        silhouette_score=float(best_mean_sil),
        quality_score=float(best_quality_score),
    )


__all__ = [
    "GAMMA",
    "DSRResult",
    "ONCResult",
    "annualized_sharpe",
    "non_annualized_sharpe",
    "probabilistic_sharpe_ratio",
    "expected_max_sharpe",
    "deflated_sharpe_ratio",
    "minimum_backtest_length",
    "onc_effective_trials",
]
