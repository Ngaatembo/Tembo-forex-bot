"""Step-1 validation maths: purged splits, PSR/DSR, PBO, registry."""

import numpy as np
import pytest

from app.research.trial_registry import bootstrap_historical_trials, record_trial, trial_count
from app.research.validation_maths import (
    combinatorial_purged_splits,
    cscv_pbo,
    deflated_sharpe_ratio,
    probabilistic_sharpe_ratio,
    purged_kfold_indices,
    sharpe,
    stationary_bootstrap_ci,
)


def test_purged_kfold_respects_purge_and_embargo():
    n, embargo, horizon = 200, 5, 3
    for train, test in purged_kfold_indices(n, n_splits=5, embargo=embargo, label_horizon=horizon):
        lo, hi = test.min(), test.max()
        # no train index within horizon before / horizon+embargo after the test block
        assert not ((train >= lo - horizon) & (train <= hi + horizon + embargo)).any()
        assert len(set(train) & set(test)) == 0


def test_cpcv_split_count():
    splits = list(combinatorial_purged_splits(1000, n_groups=10, n_test_groups=2, embargo=10))
    assert len(splits) == 45  # C(10,2)


def test_psr_zero_sharpe_is_half():
    rng = np.random.default_rng(7)
    r = rng.normal(0, 1, 500)
    r = r - r.mean()  # exactly zero-mean -> SR 0
    assert probabilistic_sharpe_ratio(r, benchmark_sr=0.0) == pytest.approx(0.5, abs=1e-6)


def test_dsr_penalises_many_trials():
    rng = np.random.default_rng(3)
    r = rng.normal(0.001, 0.01, 500)  # mild positive Sharpe
    dsr_few = deflated_sharpe_ratio(r, n_trials=2, sr_variance_across_trials=0.05)
    dsr_many = deflated_sharpe_ratio(r, n_trials=5000, sr_variance_across_trials=0.05)
    assert dsr_many < dsr_few


def test_pbo_high_for_noise_low_for_real_edge():
    rng = np.random.default_rng(11)
    noise = rng.normal(0, 0.01, size=(2000, 12))
    assert cscv_pbo(noise, n_blocks=10) > 0.35
    edge = noise.copy()
    edge[:, 0] += rng.normal(0.002, 0.01, 2000)  # candidate 0 has a real edge
    assert cscv_pbo(edge, n_blocks=10) < 0.2


def test_stationary_bootstrap_ci_brackets_mean():
    rng = np.random.default_rng(5)
    r = rng.normal(0.001, 0.01, 400)
    lo, hi = stationary_bootstrap_ci(r)
    assert lo < r.mean() < hi


def test_registry_dedupes_and_bootstraps(tmp_path):
    path = tmp_path / "registry.jsonl"
    rec = {"experiment": "t", "instrument": "EUR/USD", "timeframe": "h1",
           "family": "sma", "params": {"fast": 10}, "data_source": "test"}
    record_trial(rec, path)
    record_trial(rec, path)
    assert trial_count(path) == 1

    results = tmp_path / "results"
    results.mkdir()
    import json as _json
    (results / "validated_strategy_configs.json").write_text(_json.dumps([
        {"config_id": "a", "instrument": "EUR/USD", "timeframe": "h1", "strategy_family": "sma",
         "evidence_period_start": "2020", "evidence_period_end": "2021", "gate_status": "CLOSED", "verdict": "X"},
    ]))
    out = bootstrap_historical_trials(path, results)
    assert out["total_trials"] == 2
