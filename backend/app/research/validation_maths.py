"""
Selection-aware validation maths (Step 1 of the AI-tools research report).

Tembo-owned implementations, written against the published formulas
(Bailey & Lopez de Prado, "The Deflated Sharpe Ratio", and the
Combinatorial Symmetric Cross-Validation procedure for the Probability
of Backtest Overfitting) instead of depending blindly on an external
0.x package. Pure numpy/python — no sklearn, no I/O, no broker access.

Implemented:
- purged K-fold and Combinatorial Purged Cross-Validation (CPCV) index
  splitters with purge + embargo around every test block
- Probabilistic Sharpe Ratio (PSR) and Deflated Sharpe Ratio (DSR)
- Probability of Backtest Overfitting (PBO) via CSCV
- stationary-bootstrap CI for the mean return (Politis & Romano style)

These functions DESCRIBE evidence. They cannot authorize trading, and a
high DSR here is never a profit claim — see research/results reports.
"""

from __future__ import annotations

import math
from itertools import combinations

import numpy as np

_EULER_GAMMA = 0.5772156649015329


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    """Inverse standard normal CDF via the stdlib (exact enough, no deps)."""
    from statistics import NormalDist

    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    return NormalDist().inv_cdf(p)


def _group_bounds(n: int, n_groups: int) -> list[tuple[int, int]]:
    edges = np.linspace(0, n, n_groups + 1).round().astype(int)
    return [(int(edges[i]), int(edges[i + 1])) for i in range(n_groups)]


def purged_kfold_indices(n: int, n_splits: int = 5, embargo: int = 0, label_horizon: int = 1):
    """Contiguous K-fold with purge (label_horizon before/after test is
    dropped from train) and embargo (extra samples dropped from train
    after each test block). Yields (train_idx, test_idx) int arrays."""
    if n_splits < 2 or n < n_splits:
        raise ValueError("n_splits must be >=2 and <= n")
    for start, end in _group_bounds(n, n_splits):
        test = np.arange(start, end)
        lo = max(0, start - label_horizon)
        hi = min(n, end + label_horizon + embargo)
        mask = np.ones(n, dtype=bool)
        mask[lo:hi] = False
        train = np.nonzero(mask)[0]
        yield train, test


def combinatorial_purged_splits(n: int, n_groups: int = 10, n_test_groups: int = 2,
                                embargo: int = 0, label_horizon: int = 1):
    """CPCV: every combination of `n_test_groups` groups forms a test set
    (C(n_groups, n_test_groups) splits); train excludes test groups plus
    purged/embargoed neighbours of each test group."""
    if not (1 <= n_test_groups < n_groups):
        raise ValueError("need 1 <= n_test_groups < n_groups")
    bounds = _group_bounds(n, n_groups)
    for combo in combinations(range(n_groups), n_test_groups):
        test_parts = [np.arange(bounds[g][0], bounds[g][1]) for g in combo]
        test = np.concatenate(test_parts)
        mask = np.ones(n, dtype=bool)
        for g in combo:
            lo = max(0, bounds[g][0] - label_horizon)
            hi = min(n, bounds[g][1] + label_horizon + embargo)
            mask[lo:hi] = False
        train = np.nonzero(mask)[0]
        yield train, test


def sharpe(returns) -> float:
    r = np.asarray(returns, dtype=float)
    if r.size < 2 or r.std(ddof=1) == 0:
        return 0.0
    return float(r.mean() / r.std(ddof=1))


def probabilistic_sharpe_ratio(returns, benchmark_sr: float = 0.0) -> float:
    """PSR(SR*) = Phi( (SR - SR*) sqrt(T-1) / sqrt(1 - skew*SR + (kurt-1)/4 * SR^2) )."""
    r = np.asarray(returns, dtype=float)
    t = r.size
    if t < 3 or r.std(ddof=1) == 0:
        return 0.0
    sr = r.mean() / r.std(ddof=1)
    skew = float(((r - r.mean()) ** 3).mean() / r.std() ** 3) if r.std() else 0.0
    kurt = float(((r - r.mean()) ** 4).mean() / r.std() ** 4) if r.std() else 3.0
    denom = 1 - skew * sr + ((kurt - 1) / 4) * sr ** 2
    if denom <= 0:
        return 0.0
    stat = (sr - benchmark_sr) * math.sqrt(t - 1) / math.sqrt(denom)
    return _norm_cdf(stat)


def deflated_sharpe_ratio(returns, n_trials: int, sr_variance_across_trials: float) -> float:
    """DSR: PSR against the expected maximum Sharpe of `n_trials` independent
    trials under the null (Bailey & Lopez de Prado). Requires the variance
    of candidate Sharpes across trials — that is what the trial registry is for."""
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1")
    if sr_variance_across_trials < 0:
        raise ValueError("sr_variance must be >= 0")
    r = np.asarray(returns, dtype=float)
    n = max(n_trials, 2) if n_trials > 1 else 2
    sr0 = math.sqrt(max(sr_variance_across_trials, 0.0)) * (
        (1 - _EULER_GAMMA) * _norm_ppf(1 - 1 / n) + _EULER_GAMMA * _norm_ppf(1 - 1 / (n * math.e))
    ) if n_trials > 1 else 0.0
    return probabilistic_sharpe_ratio(r, benchmark_sr=sr0)


def _block_sharpes(block_returns: np.ndarray) -> np.ndarray:
    """Sharpe per candidate from an (blocks, candidates) return matrix."""
    out = []
    for j in range(block_returns.shape[1]):
        col = block_returns[:, j]
        out.append(col.mean() / col.std(ddof=1) if col.size > 1 and col.std(ddof=1) > 0 else 0.0)
    return np.array(out)


def cscv_pbo(returns_matrix, n_blocks: int = 10) -> float | None:
    """Probability of Backtest Overfitting via Combinatorial Symmetric CV.

    Split time into an even number of blocks; for each equal train/test
    block combination pick the in-sample best candidate and record the
    percentile (lambda) of that candidate out-of-sample. PBO is the
    fraction of combinations where lambda <= 0.5 (the IS winner lands in
    the worse half OOS). Returns None for degenerate inputs."""
    r = np.asarray(returns_matrix, dtype=float)
    if r.ndim != 2 or r.shape[0] < n_blocks * 2 or r.shape[1] < 2 or n_blocks % 2:
        return None
    bounds = _group_bounds(r.shape[0], n_blocks)
    blocks = [r[s:e] for s, e in bounds]
    below_half = 0
    combos = list(combinations(range(n_blocks), n_blocks // 2))
    for train_idx in combos:
        test_idx = [i for i in range(n_blocks) if i not in train_idx]
        is_sr = _block_sharpes(np.concatenate([blocks[i] for i in train_idx]))
        oos_sr = _block_sharpes(np.concatenate([blocks[i] for i in test_idx]))
        best = int(np.argmax(is_sr))
        rank_pct = float((oos_sr < oos_sr[best]).sum() / (len(oos_sr) - 1)) if len(oos_sr) > 1 else 0.0
        # rank percentile of the IS winner in OOS: 0 = worst, 1 = best
        lam = rank_pct
        if lam <= 0.5:
            below_half += 1
    return below_half / len(combos) if combos else None


def stationary_bootstrap_ci(returns, confidence: float = 0.95, n_resamples: int = 2000, seed: int = 42):
    """Stationary bootstrap CI for mean return (geometric block lengths,
    mean block length = n/10). Preserves serial dependence better than
    iid resampling. Returns (low, high) or None for tiny samples."""
    r = np.asarray(returns, dtype=float)
    n = r.size
    if n < 10:
        return None
    rng = np.random.default_rng(seed)
    p_new = 10.0 / n
    means = np.empty(n_resamples)
    for b in range(n_resamples):
        idx = np.empty(n, dtype=int)
        idx[0] = rng.integers(n)
        for i in range(1, n):
            idx[i] = rng.integers(n) if rng.random() < p_new else (idx[i - 1] + 1) % n
        means[b] = r[idx].mean()
    alpha = 1 - confidence
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))
