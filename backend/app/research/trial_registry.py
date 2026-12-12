"""
Trial registry (Step 1 of the AI-tools research report).

Every strategy variant Tembo has ever evaluated is a "trial". Selection
bias corrections (Deflated Sharpe, PBO, SPA) are uncomputable without
knowing how many trials produced the champion, so this registry is the
counting backbone: append-only JSONL, deduplicated by a content hash.

bootstrap_historical_trials() seeds the registry from the research
artifacts already in this repo — a FLOOR for the historical trial count,
counted transparently:
- each entry in validated_strategy_configs.json = 1 trial
- Experiment 2 neighbourhood parameter sets x instruments = 1 trial each
The true historical N is at least this; the registry only grows from here.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REGISTRY_PATH = REPO_ROOT / "research" / "results" / "trial_registry.jsonl"
RESULTS_DIR = REPO_ROOT / "research" / "results"


def trial_hash(experiment: str, instrument: str, timeframe: str, family: str, params: dict, data_source: str) -> str:
    canonical = json.dumps(
        {"experiment": experiment, "instrument": instrument, "timeframe": timeframe,
         "family": family, "params": params, "data_source": data_source},
        sort_keys=True, default=str,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:20]


def load_trials(path: Path | None = None) -> list[dict]:
    p = path or DEFAULT_REGISTRY_PATH
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def trial_count(path: Path | None = None) -> int:
    return len(load_trials(path))


def record_trial(record: dict, path: Path | None = None) -> dict:
    """Append a trial unless its content hash is already registered."""
    p = path or DEFAULT_REGISTRY_PATH
    record = dict(record)
    record.setdefault("recorded_at", datetime.now(timezone.utc).isoformat())
    record["trial_id"] = trial_hash(
        record.get("experiment", ""), record.get("instrument", ""), record.get("timeframe", ""),
        record.get("family", ""), record.get("params", {}), record.get("data_source", ""),
    )
    existing = {t.get("trial_id") for t in load_trials(p)}
    if record["trial_id"] not in existing:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
    return record


def bootstrap_historical_trials(path: Path | None = None, results_dir: Path | None = None) -> dict:
    """Seed the registry floor from existing artifacts. Idempotent."""
    rd = results_dir or RESULTS_DIR
    added = 0

    configs_path = rd / "validated_strategy_configs.json"
    if configs_path.exists():
        for cfg in json.loads(configs_path.read_text(encoding="utf-8")):
            before = trial_count(path)
            record_trial({
                "experiment": "historical_validated_configs",
                "instrument": cfg.get("instrument"), "timeframe": cfg.get("timeframe"),
                "family": cfg.get("strategy_family"), "params": {"config_id": cfg.get("config_id")},
                "data_source": f"{cfg.get('evidence_period_start')}..{cfg.get('evidence_period_end')}",
                "gate_status_at_creation": cfg.get("gate_status"), "verdict": cfg.get("verdict"),
                "source": "bootstrap:validated_strategy_configs.json",
            }, path)
            added += trial_count(path) - before

    exp2_path = rd / "edge_validation_experiment_2.json"
    if exp2_path.exists():
        exp2 = json.loads(exp2_path.read_text(encoding="utf-8"))
        neighbourhoods = exp2.get("neighborhoods", {})
        instruments = list((exp2.get("results") or {}).keys())
        for instrument in instruments:
            for family, param_sets in neighbourhoods.items():
                for params in param_sets:
                    before = trial_count(path)
                    record_trial({
                        "experiment": "edge_validation_experiment_2",
                        "instrument": instrument, "timeframe": "h1",
                        "family": family, "params": {"neighbourhood": params},
                        "data_source": str(exp2.get("dataset_source", "exp2")),
                        "source": "bootstrap:edge_validation_experiment_2.json",
                    }, path)
                    added += trial_count(path) - before

    return {"added": added, "total_trials": trial_count(path),
            "note": "Registry floor. True historical N >= this count."}
