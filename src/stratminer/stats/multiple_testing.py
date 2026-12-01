"""Multiple-testing corrections for strategy mining.

Mining thousands of candidates guarantees impressive-looking winners even when
no strategy has skill. Hansen's (2005) Superior Predictive Ability (SPA) test
asks whether *any* candidate beats a benchmark after accounting for the full
search, and White's (2000) Reality Check is reported alongside it.

``arch.bootstrap.SPA`` treats its inputs as **losses** (smaller is better), so
return series are negated before being handed over. The sign convention is
exercised directly in ``tests/test_stats_verify.py`` with a synthetic
positive-alpha strategy.
"""

from __future__ import annotations

import numpy as np
from arch.bootstrap import SPA
from pydantic import BaseModel, ConfigDict


class SPAResult(BaseModel):
    """Outcome of Hansen's SPA test (plus a White Reality Check p-value)."""

    model_config = ConfigDict(extra="forbid")

    p_value_consistent: float
    p_value_lower: float
    p_value_upper: float
    rc_p_value: float
    reps: int
    block_size: int


def _stationary_bootstrap_indices(
    n_obs: int, block_size: int, rng: np.random.Generator
) -> np.ndarray:
    """Politis-Romano stationary bootstrap index vector."""
    if block_size <= 1:
        return rng.integers(0, n_obs, size=n_obs)
    p = 1.0 / float(block_size)
    lengths = rng.geometric(p, size=max(4, n_obs // block_size + 4))
    while int(lengths.sum()) < n_obs:
        extra = rng.geometric(p, size=max(4, lengths.size))
        lengths = np.concatenate([lengths, extra])
    n_blocks = lengths.size
    starts = rng.integers(0, n_obs, size=n_blocks)
    block_ids = np.repeat(np.arange(n_blocks), lengths)
    offsets = np.arange(block_ids.size) - np.repeat(
        np.concatenate([[0], np.cumsum(lengths)[:-1]]), lengths
    )
    idx = (starts[block_ids] + offsets) % n_obs
    return idx[:n_obs]


def _reality_check_p_value(
    diffs: np.ndarray, block_size: int, reps: int, rng: np.random.Generator
) -> float:
    """White's Reality Check p-value for ``H0: max_i E[diff_i] <= 0``."""
    n_obs = diffs.shape[0]
    means = diffs.mean(axis=0)
    observed = float(np.sqrt(n_obs) * np.max(means))
    exceed = 0
    for _ in range(reps):
        idx = _stationary_bootstrap_indices(n_obs, block_size, rng)
        boot_means = diffs[idx].mean(axis=0)
        stat = float(np.sqrt(n_obs) * np.max(boot_means - means))
        if stat >= observed:
            exceed += 1
    return float((exceed + 1) / (reps + 1))


def run_hansen_spa(
    strategy_returns_matrix: np.ndarray,
    *,
    benchmark_returns: np.ndarray | None = None,
    reps: int = 500,
    block_size: int = 10,
    seed: int = 42,
) -> SPAResult:
    """Run Hansen's SPA test on a matrix of candidate strategy returns.

    Higher returns are better. The benchmark defaults to zero (``H0``: no
    strategy has positive expected return). Returns the consistent, lower and
    upper SPA p-values together with a Reality Check p-value.
    """
    models = np.asarray(strategy_returns_matrix, dtype=float)
    if models.ndim == 1:
        models = models[:, None]
    if models.ndim != 2:
        raise ValueError("strategy_returns_matrix must be 2-D (T, N)")
    n_obs, n_models = models.shape
    if n_obs < 2 or n_models < 1:
        raise ValueError("need at least two observations and one strategy")
    if not np.all(np.isfinite(models)):
        raise ValueError("strategy returns must be finite")

    if benchmark_returns is None:
        benchmark = np.zeros(n_obs, dtype=float)
    else:
        benchmark = np.asarray(benchmark_returns, dtype=float).ravel()
        if benchmark.shape != (n_obs,):
            raise ValueError("benchmark_returns must have length T")
        if not np.all(np.isfinite(benchmark)):
            raise ValueError("benchmark returns must be finite")

    # arch treats inputs as losses: negate returns so larger return = smaller loss.
    spa = SPA(
        -benchmark,
        -models,
        block_size=int(block_size),
        reps=int(reps),
        seed=seed,
    )
    spa.compute()
    pvalues = spa.pvalues
    rc_p = _reality_check_p_value(
        models - benchmark[:, None],
        int(block_size),
        int(reps),
        np.random.default_rng(seed),
    )

    return SPAResult(
        p_value_consistent=float(pvalues["consistent"]),
        p_value_lower=float(pvalues["lower"]),
        p_value_upper=float(pvalues["upper"]),
        rc_p_value=float(rc_p),
        reps=int(reps),
        block_size=int(block_size),
    )


__all__ = ["SPAResult", "run_hansen_spa"]
