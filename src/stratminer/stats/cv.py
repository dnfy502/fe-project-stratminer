"""Leakage-safe cross-validation splitters for financial time series.

Standard K-fold is catastrophic for overlapping-label strategies: information
from the test fold bleeds into adjacent training samples. These splitters
implement the López de Prado (2018) remedies:

* purging -- drop training samples whose label interval ``[i, t1[i]]`` overlaps
  the test fold;
* embargo -- additionally drop a small fraction of samples immediately *after*
  the test fold, where serial correlation still leaks information.

:class:`CombinatorialPurgedKFold` and :class:`WalkForwardSplitter` round out the
toolkit used by the verification suite.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from itertools import combinations

import numpy as np


def _as_t1(n_samples: int, t1: Sequence[int] | np.ndarray | None) -> np.ndarray:
    if t1 is None:
        return np.arange(n_samples, dtype=np.intp)
    arr = np.asarray(t1, dtype=np.intp)
    if arr.shape != (n_samples,):
        raise ValueError(f"t1 must have shape ({n_samples},), got {arr.shape}")
    return arr


def _purge_and_embargo(
    n_samples: int,
    t1: np.ndarray,
    test_blocks: Sequence[tuple[int, int]],
    embargo: int,
) -> np.ndarray:
    """Return the boolean mask of train samples allowed by purge + embargo."""
    allowed = np.ones(n_samples, dtype=bool)
    indices = np.arange(n_samples)
    for start, end in test_blocks:
        # Purge: label interval [i, t1[i]] intersects [start, end].
        overlap = (t1 >= start) & (indices <= end)
        allowed &= ~overlap
        # Embargo: samples immediately after the test block still leak.
        if embargo > 0:
            embargoed = (indices > end) & (indices <= end + embargo)
            allowed &= ~embargoed
    return allowed


class PurgedKFold:
    """K-fold splitter with purging and an optional post-test embargo."""

    def __init__(self, n_splits: int = 5, embargo_pct: float = 0.01) -> None:
        if n_splits < 2:
            raise ValueError("n_splits must be >= 2")
        if not 0.0 <= embargo_pct < 1.0:
            raise ValueError("embargo_pct must be in [0, 1)")
        self.n_splits = int(n_splits)
        self.embargo_pct = float(embargo_pct)

    def split(
        self, n_samples: int, t1: Sequence[int] | np.ndarray | None = None
    ) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        if n_samples < self.n_splits:
            raise ValueError("n_samples must be >= n_splits")
        t1_arr = _as_t1(n_samples, t1)
        indices = np.arange(n_samples, dtype=np.intp)
        embargo = int(math.ceil(n_samples * self.embargo_pct))
        for test_idx in np.array_split(indices, self.n_splits):
            test_start = int(test_idx[0])
            test_end = int(test_idx[-1])
            allowed = _purge_and_embargo(
                n_samples, t1_arr, [(test_start, test_end)], embargo
            )
            allowed[test_idx] = False
            train_idx = indices[allowed]
            yield train_idx, test_idx


class CombinatorialPurgedKFold:
    """All ``C(n_splits, n_test_splits)`` purged/embargoed test combinations.

    Each split holds out a different combination of contiguous folds; the
    remaining folds are training data after purging and embargoing.
    """

    def __init__(
        self,
        n_splits: int = 6,
        n_test_splits: int = 2,
        embargo_pct: float = 0.01,
    ) -> None:
        if n_splits < 2:
            raise ValueError("n_splits must be >= 2")
        if not 1 <= n_test_splits < n_splits:
            raise ValueError("n_test_splits must be in [1, n_splits)")
        if not 0.0 <= embargo_pct < 1.0:
            raise ValueError("embargo_pct must be in [0, 1)")
        self.n_splits = int(n_splits)
        self.n_test_splits = int(n_test_splits)
        self.embargo_pct = float(embargo_pct)

    @property
    def n_combinations(self) -> int:
        return math.comb(self.n_splits, self.n_test_splits)

    def split(
        self, n_samples: int, t1: Sequence[int] | np.ndarray | None = None
    ) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        if n_samples < self.n_splits:
            raise ValueError("n_samples must be >= n_splits")
        t1_arr = _as_t1(n_samples, t1)
        indices = np.arange(n_samples, dtype=np.intp)
        embargo = int(math.ceil(n_samples * self.embargo_pct))
        folds = np.array_split(indices, self.n_splits)
        block_bounds = [(int(f[0]), int(f[-1])) for f in folds]

        for combo in combinations(range(self.n_splits), self.n_test_splits):
            test_idx = np.concatenate([folds[i] for i in combo])
            blocks = [block_bounds[i] for i in combo]
            allowed = _purge_and_embargo(n_samples, t1_arr, blocks, embargo)
            allowed[test_idx] = False
            yield indices[allowed], test_idx


class WalkForwardSplitter:
    """Chronological walk-forward splits with an optional embargo gap."""

    def __init__(
        self,
        train_size: int,
        test_size: int,
        step_size: int | None = None,
        embargo_size: int = 0,
        expanding: bool = False,
    ) -> None:
        if train_size <= 0 or test_size <= 0:
            raise ValueError("train_size and test_size must be positive")
        if step_size is not None and step_size <= 0:
            raise ValueError("step_size must be positive")
        if embargo_size < 0:
            raise ValueError("embargo_size must be non-negative")
        self.train_size = int(train_size)
        self.test_size = int(test_size)
        self.step_size = int(step_size) if step_size is not None else int(test_size)
        self.embargo_size = int(embargo_size)
        self.expanding = bool(expanding)

    def split(self, n_samples: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
        if n_samples <= 0:
            raise ValueError("n_samples must be positive")
        indices = np.arange(n_samples, dtype=np.intp)
        train_end = self.train_size
        while True:
            test_start = train_end + self.embargo_size
            test_end = test_start + self.test_size
            if test_end > n_samples:
                break
            train_start = 0 if self.expanding else train_end - self.train_size
            train_idx = indices[train_start:train_end]
            test_idx = indices[test_start:test_end]
            yield train_idx, test_idx
            train_end += self.step_size


__all__ = ["PurgedKFold", "CombinatorialPurgedKFold", "WalkForwardSplitter"]
