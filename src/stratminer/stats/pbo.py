"""Combinatorially symmetric cross-validation (CSCV) probability of backtest
overfitting (PBO).

Bailey, Borwein, López de Prado & Zhu (2016). The idea is simple and brutally
effective: split the return history into an even number of contiguous blocks,
form every balanced IS/OOS split of those blocks, select the strategy with the
best in-sample Sharpe ratio, and record where that strategy ranks out of sample.
Under pure noise the selected strategy's OOS rank is uniform, so the logit of
the relative rank is centred on zero and roughly half the splits show
``logit <= 0`` -- a PBO near 0.5. Genuine skill pushes PBO toward zero.
"""

from __future__ import annotations

import math
from itertools import combinations

import numpy as np
from pydantic import BaseModel, ConfigDict
from scipy.stats import spearmanr


class PBOResult(BaseModel):
    """Outcome of a CSCV probability-of-backtest-overfitting run."""

    model_config = ConfigDict(extra="forbid")

    pbo: float
    n_blocks: int
    n_combinations: int
    logits: list[float]
    median_logit: float
    is_oos_rank_corr: float
    prob_oos_loss: float


def _combinations(
    n_blocks: int, n_is: int, max_combinations: int, rng: np.random.Generator
) -> np.ndarray:
    total = math.comb(n_blocks, n_is)
    if total <= max_combinations:
        return np.array(list(combinations(range(n_blocks), n_is)), dtype=np.intp)

    selected: set[tuple[int, ...]] = set()
    while len(selected) < max_combinations:
        draw = tuple(sorted(rng.choice(n_blocks, size=n_is, replace=False).tolist()))
        selected.add(draw)
    return np.array(sorted(selected), dtype=np.intp)


def _sharpe_from_moments(
    sums: np.ndarray, sumsqs: np.ndarray, n_obs: int
) -> np.ndarray:
    """Per-strategy Sharpe from aggregated sum / sum-of-squares arrays."""
    mean = sums / float(n_obs)
    # var = (sumsq - sum**2 / n) / (n - 1) = (sumsq - sum * mean) / (n - 1)
    var = (sumsqs - sums * mean) / float(max(n_obs - 1, 1))
    var = np.maximum(var, 1e-18)
    return mean / np.sqrt(var)


def deduplicate_trial_matrix(
    matrix: np.ndarray, corr_threshold: float = 0.90
) -> tuple[np.ndarray, list[int]]:
    """Drop near-duplicate strategy columns before computing CSCV PBO.

    Columns are ranked by annualized Sharpe (descending) and greedily kept when
    their maximum Pearson correlation with every already-kept column stays below
    ``corr_threshold``. If fewer than two columns survive and the input had at
    least two, the two highest-Sharpe columns are retained so CSCV can still run.
    """

    mat = np.asarray(matrix, dtype=float)
    if mat.ndim != 2:
        raise ValueError("matrix must be 2-D (T, N)")
    if not np.all(np.isfinite(mat)):
        raise ValueError("matrix must contain only finite values")

    n_obs, n_cols = mat.shape
    if n_cols == 0:
        return mat.copy(), []
    if n_cols == 1:
        return mat.copy(), [0]

    if n_obs >= 2:
        mean = mat.mean(axis=0)
        std = mat.std(axis=0, ddof=1)
        sharpe = np.zeros(n_cols, dtype=float)
        positive = std > 1e-18
        sharpe[positive] = mean[positive] / std[positive] * math.sqrt(252.0)
        # A flat column with no volatility has no ranking information.
        sharpe[~positive] = 0.0
    else:
        sharpe = np.zeros(n_cols, dtype=float)

    order = np.argsort(-sharpe, kind="stable")

    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(mat, rowvar=False)
    corr = np.nan_to_num(np.atleast_2d(corr), nan=0.0, posinf=0.0, neginf=0.0)

    kept: list[int] = []
    for column in order:
        column = int(column)
        if not kept:
            kept.append(column)
            continue
        max_corr = max(float(corr[column, other]) for other in kept)
        if max_corr < float(corr_threshold):
            kept.append(column)

    if len(kept) < 2:
        kept = [int(column) for column in order[:2]]

    kept = sorted(set(kept))
    return mat[:, kept].copy(), kept


def cscv_pbo(
    return_matrix: np.ndarray,
    *,
    n_blocks: int = 16,
    max_combinations: int = 12870,
    random_state: int = 42,
) -> PBOResult:
    """Compute the CSCV probability of backtest overfitting.

    Parameters
    ----------
    return_matrix:
        ``(T, N)`` matrix of per-period strategy returns (higher is better).
    n_blocks:
        Even number of contiguous time blocks (``>= 4``).
    max_combinations:
        Cap on evaluated splits. The default covers ``C(16, 8) = 12,870``
        exactly; larger block counts are randomly subsampled (seeded).
    random_state:
        Seed for split subsampling.
    """
    mat = np.asarray(return_matrix, dtype=float)
    if mat.ndim != 2:
        raise ValueError("return_matrix must be 2-D (T, N)")
    n_obs, n_strategies = mat.shape
    if n_strategies < 2:
        raise ValueError("cscv_pbo requires at least two strategies")
    if n_blocks < 4 or n_blocks % 2 != 0:
        raise ValueError("n_blocks must be an even integer >= 4")
    if n_obs < n_blocks * 2:
        raise ValueError("need at least two observations per block")
    if not np.all(np.isfinite(mat)):
        raise ValueError("return_matrix must contain only finite values")
    if max_combinations < 1:
        raise ValueError("max_combinations must be positive")

    block_len = n_obs // n_blocks
    usable = block_len * n_blocks
    mat = mat[n_obs - usable :]
    blocks = mat.reshape(n_blocks, block_len, n_strategies)

    block_sum = blocks.sum(axis=1)  # (B, N)
    block_sumsq = np.square(blocks).sum(axis=1)  # (B, N)
    total_sum = block_sum.sum(axis=0)
    total_sumsq = block_sumsq.sum(axis=0)

    n_is_blocks = n_blocks // 2
    n_oos_blocks = n_blocks - n_is_blocks
    rng = np.random.default_rng(random_state)
    combos = _combinations(n_blocks, n_is_blocks, max_combinations, rng)
    n_comb = combos.shape[0]

    mask = np.zeros((n_comb, n_blocks), dtype=float)
    mask[np.arange(n_comb)[:, None], combos] = 1.0

    is_sum = mask @ block_sum
    is_sumsq = mask @ block_sumsq
    oos_sum = total_sum[None, :] - is_sum
    oos_sumsq = total_sumsq[None, :] - is_sumsq

    n_is_obs = n_is_blocks * block_len
    n_oos_obs = n_oos_blocks * block_len

    sr_is = _sharpe_from_moments(is_sum, is_sumsq, n_is_obs)
    sr_oos = _sharpe_from_moments(oos_sum, oos_sumsq, n_oos_obs)

    sr_is = np.nan_to_num(sr_is, nan=-np.inf, posinf=np.inf, neginf=-np.inf)
    sr_oos_safe = np.nan_to_num(sr_oos, nan=-np.inf, posinf=np.inf, neginf=-np.inf)

    rows = np.arange(n_comb)
    n_star = np.argmax(sr_is, axis=1)

    # 1-based OOS rank of the selected strategy (ascending, higher SR = larger).
    # Counting strictly-greater values avoids materialising a (n_comb, N) rank
    # matrix, which keeps the full C(16, 8) sweep comfortably under 0.2s.
    selected_oos = sr_oos[rows, n_star]
    selected_rank = 1 + np.sum(sr_oos_safe < selected_oos[:, None], axis=1)
    w_bar = selected_rank / float(n_strategies + 1)
    w_bar = np.clip(w_bar, 1e-12, 1.0 - 1e-12)
    logits = np.log(w_bar / (1.0 - w_bar))

    selected_is = sr_is[rows, n_star]

    pbo = float(np.mean(logits <= 0.0))
    prob_oos_loss = float(np.mean(selected_oos <= 0.0))
    median_logit = float(np.median(logits))

    corr = 0.0
    if np.std(selected_is) > 1e-12 and np.std(selected_oos) > 1e-12:
        statistic = spearmanr(selected_is, selected_oos).statistic
        if np.isfinite(statistic):
            corr = float(statistic)

    return PBOResult(
        pbo=pbo,
        n_blocks=int(n_blocks),
        n_combinations=int(n_comb),
        logits=[float(v) for v in logits],
        median_logit=median_logit,
        is_oos_rank_corr=corr,
        prob_oos_loss=prob_oos_loss,
    )


__all__ = ["PBOResult", "cscv_pbo", "deduplicate_trial_matrix"]
