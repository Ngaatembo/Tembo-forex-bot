"""
Read-only research endpoints. Every route here is GET — there is no
POST/PUT/DELETE anywhere in this router, and none is needed: hypothesis
registration and experiment execution happen via the Python API
(app.research.hypothesis_registry, app.research.research_experiment)
today, run from trusted scripts, not from an HTTP request body. This
is deliberate: an endpoint that accepted a hypothesis definition over
HTTP would be a much larger attack surface than one that only ever
reads from the on-disk registries these scripts already produced.

No endpoint here executes anything, calls a broker, or accepts
arbitrary code in any form — see test_research_security_boundary.py's
API-level check.
"""

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app.core.config import get_settings
from app.research.family_saturation import CandidateEvidenceSummary, compute_family_saturation
from app.research.hypothesis import HypothesisType
from app.research.hypothesis_registry import get_hypothesis, list_hypotheses
from app.research.research_experiment import load_research_experiments
from app.research.strategy_candidate import load_candidates
from app.research.strategy_selector import select_strategy
from app.research.trial_registry import load_trials
from app.research.validated_strategy_config import ValidatedStrategyConfig
from app.research.verdict import Verdict

router = APIRouter(prefix="/research", tags=["research"])

# Same on-disk registries the research scripts write to — see
# scripts/run_phase7_hypotheses.py.
_HYPOTHESIS_REGISTRY_PATH = str(
    Path(__file__).resolve().parents[4] / "research" / "results" / "phase_7_hypothesis_registry.json"
)
_EXPERIMENT_REGISTRY_PATH = str(
    Path(__file__).resolve().parents[4] / "research" / "results" / "phase_7_research_experiments.json"
)
_CANDIDATE_REGISTRY_PATH = str(
    Path(__file__).resolve().parents[4] / "research" / "results" / "phase_10_strategy_candidates.json"
)

_RESULTS_DIR = Path(__file__).resolve().parents[4] / "research" / "results"
_CONFIG_REGISTRY_PATH = _RESULTS_DIR / "validated_strategy_configs.json"
_TRIAL_REGISTRY_PATH = _RESULTS_DIR / "trial_registry.jsonl"
_WAVE4_PATH = _RESULTS_DIR / "wave4_strategy_trials.json"
_LIVE_UNIVERSE = ("EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD")


def _load_json(path: Path, default):
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        # Research is an evidence viewer: a malformed artifact must degrade
        # to an honest empty/unknown state, never take the whole API down.
        return default


def _load_validated_configs() -> list[ValidatedStrategyConfig]:
    records = _load_json(_CONFIG_REGISTRY_PATH, [])
    configs: list[ValidatedStrategyConfig] = []
    for record in records:
        try:
            configs.append(ValidatedStrategyConfig.from_dict(record))
        except Exception:
            continue
    return configs


def _config_summary(config: ValidatedStrategyConfig) -> dict:
    return {
        "config_id": config.config_id,
        "candidate_id": config.candidate_id,
        "instrument": config.instrument,
        "timeframe": config.timeframe,
        "strategy_family": config.strategy_family.value,
        "parameters": config.parameters,
        "exit_config_summary": config.exit_config_summary,
        "cost_assumptions": config.cost_assumptions,
        "evidence_period_start": config.evidence_period_start,
        "evidence_period_end": config.evidence_period_end,
        "gate_status": config.gate_status,
        "verdict": config.verdict,
        "statistical_level": config.statistical_level,
        "regime_evidence": config.regime_evidence,
        "created_at": config.created_at,
    }


def _live_selection(configs: list[ValidatedStrategyConfig]) -> list[dict]:
    rows = []
    for instrument in _LIVE_UNIVERSE:
        selection = select_strategy(instrument, "h1", configs)
        selected = next(
            (c for c in configs if c.config_id == selection.selected_config_id),
            None,
        )
        rows.append({
            "instrument": instrument,
            "timeframe": "h1",
            "status": selection.status,
            "selected_config": _config_summary(selected) if selected else None,
            "reason": selection.reason,
            "research_recommendation": selection.research_recommendation,
            "considered": [
                {"config_id": c.config_id, "gate_status": c.gate_status, "reason": c.reason}
                for c in selection.considered
            ],
        })
    return rows


def _compact_trial(trial: dict) -> dict:
    metrics = trial.get("metrics") or {}
    return {
        "trial_id": trial.get("trial_id"),
        "experiment": trial.get("experiment"),
        "instrument": trial.get("instrument"),
        "timeframe": trial.get("timeframe"),
        "family": trial.get("family"),
        "params": trial.get("params") or {},
        "verdict": trial.get("verdict"),
        "gate_status_at_creation": trial.get("gate_status_at_creation"),
        "recorded_at": trial.get("recorded_at"),
        "source": trial.get("source"),
        "metrics": {
            "trades": metrics.get("trades", trial.get("trades")),
            "profit_factor": metrics.get("profit_factor"),
            "mean_r": metrics.get("mean_r"),
            "max_equity_dd": metrics.get("max_equity_dd"),
        },
        "deflated_sharpe": trial.get("deflated_sharpe"),
    }


def _registry_summary(trials: list[dict]) -> dict:
    verdict_counts = Counter(t.get("verdict") or "UNRECORDED" for t in trials)
    gate_counts = Counter(t.get("gate_status_at_creation") or "UNRECORDED" for t in trials)

    by_experiment: dict[str, list[dict]] = defaultdict(list)
    by_family: dict[str, list[dict]] = defaultdict(list)
    by_instrument: dict[str, list[dict]] = defaultdict(list)
    for trial in trials:
        by_experiment[trial.get("experiment") or "unknown"].append(trial)
        by_family[trial.get("family") or "unknown"].append(trial)
        by_instrument[trial.get("instrument") or "unknown"].append(trial)

    support_verdicts = ("REJECTED", "OUT_OF_SAMPLE_FAILED", "FAIL_RESEARCH_GATE", "OVERFIT_SUSPECTED")
    positive_verdicts = ("PROMISING", "VALIDATED_FOR_PAPER_TRADING")

    def _group(name: str, rows: list[dict]) -> dict:
        counts = Counter(r.get("verdict") or "UNRECORDED" for r in rows)
        last = max((r.get("recorded_at") or "" for r in rows), default="") or None
        return {
            "name": name,
            "trial_count": len(rows),
            "verdict_counts": dict(counts),
            "failed_count": sum(counts.get(v, 0) for v in support_verdicts),
            "promising_count": sum(counts.get(v, 0) for v in positive_verdicts),
            "pending_count": counts.get("UNRECORDED", 0),
            "instruments": sorted({r.get("instrument") for r in rows if r.get("instrument")}),
            "last_recorded_at": last,
        }

    ordered_trials = sorted(trials, key=lambda t: t.get("recorded_at") or "", reverse=True)
    return {
        "total_trials": len(trials),
        "verdict_counts": dict(verdict_counts),
        "gate_status_counts": dict(gate_counts),
        "by_experiment": [_group(name, rows) for name, rows in sorted(
            by_experiment.items(), key=lambda item: (-len(item[1]), item[0])
        )],
        "by_family": [_group(name, rows) for name, rows in sorted(
            by_family.items(), key=lambda item: (-len(item[1]), item[0])
        )],
        "by_instrument": [
            {"instrument": name, "trial_count": len(rows)}
            for name, rows in sorted(by_instrument.items(), key=lambda item: (-len(item[1]), item[0]))
        ],
        "trials": [_compact_trial(t) for t in ordered_trials],
    }


def _wave4_summary() -> dict:
    raw = _load_json(_WAVE4_PATH, {})
    trials = raw.get("trials") or []
    if not trials:
        return {"available": False}

    gate_pass_counts: Counter[str] = Counter()
    for trial in trials:
        for gate, passed in (trial.get("gates") or {}).items():
            if passed:
                gate_pass_counts[gate] += 1

    by_family: dict[str, list[dict]] = defaultdict(list)
    for trial in trials:
        by_family[trial.get("family") or "unknown"].append(trial)

    families = []
    for family, rows in sorted(by_family.items(), key=lambda item: (-len(item[1]), item[0])):
        metrics = [r.get("metrics") or {} for r in rows]
        pfs = [m.get("profit_factor") for m in metrics if isinstance(m.get("profit_factor"), (int, float))]
        dsrs = [r.get("deflated_sharpe") for r in rows if isinstance(r.get("deflated_sharpe"), (int, float))]
        dds = [m.get("max_equity_dd") for m in metrics if isinstance(m.get("max_equity_dd"), (int, float))]
        mean_rs = [m.get("mean_r") for m in metrics if isinstance(m.get("mean_r"), (int, float))]
        families.append({
            "family": family,
            "trials": len(rows),
            "passed": sum(1 for r in rows if r.get("passed_all_gates")),
            "best_profit_factor": round(max(pfs), 3) if pfs else None,
            "best_deflated_sharpe": round(max(dsrs), 4) if dsrs else None,
            "best_max_equity_dd": round(min(dds), 4) if dds else None,
            "best_mean_r": round(max(mean_rs), 4) if mean_rs else None,
        })

    compact_trials = []
    for trial in trials:
        metrics = trial.get("metrics") or {}
        compact_trials.append({
            "experiment": trial.get("experiment"),
            "instrument": trial.get("instrument"),
            "family": trial.get("family"),
            "params": trial.get("params") or {},
            "metrics": {
                "trades": metrics.get("trades"),
                "win_rate": metrics.get("win_rate"),
                "profit_factor": metrics.get("profit_factor"),
                "mean_r": metrics.get("mean_r"),
                "cpcv_path_median_pf": metrics.get("cpcv_path_median_pf"),
                "cpcv_paths_positive": metrics.get("cpcv_paths_positive"),
                "max_equity_dd": metrics.get("max_equity_dd"),
            },
            "deflated_sharpe": trial.get("deflated_sharpe"),
            "gates": trial.get("gates") or {},
            "passed_all_gates": bool(trial.get("passed_all_gates")),
            "verdict": trial.get("verdict"),
        })

    pre_registration = raw.get("pre_registration") or {}
    summary = raw.get("summary") or {}
    return {
        "available": True,
        "experiment": raw.get("experiment"),
        "generated_at": raw.get("generated_at"),
        "total_trials": summary.get("total_trials", len(trials)),
        "passed_all_gates": summary.get("passed_all_gates", 0),
        "gates": pre_registration.get("gates") or {},
        "data": raw.get("data") or {},
        "costs": raw.get("costs") or {},
        "note": raw.get("note"),
        "gate_pass_counts": dict(gate_pass_counts),
        "families": families,
        "trials": compact_trials,
    }


@router.get("/overview")
async def get_overview() -> dict:
    """One live view of every research artifact Tembo actually keeps.

    Read-only by construction: this assembles the on-disk registries and the
    same deterministic selector the bot uses. It cannot register a hypothesis,
    run a backtest, or reach a broker.
    """
    settings = get_settings()
    configs = _load_validated_configs()
    trials = load_trials(_TRIAL_REGISTRY_PATH)
    wave4 = _wave4_summary()

    promising = [c for c in configs if c.gate_status == "PROMISING"]
    paper_candidates = [c for c in configs if c.gate_status == "PAPER_CANDIDATE"]
    rejected = [c for c in configs if c.gate_status in ("REJECT_EARLY", "CLOSED")]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": {
            "read_only": True,
            "live_execution_enabled": bool(settings.enable_live_execution),
            "demo_execution_enabled": bool(settings.enable_demo_execution),
            "demo_instrument": settings.demo_execution_instrument,
            "demo_config_id": settings.demo_execution_config_id,
        },
        "totals": {
            "registered_trials": len(trials),
            "validated_configs": len(configs),
            "promising_configs": len(promising),
            "paper_candidate_configs": len(paper_candidates),
            "rejected_configs": len(rejected),
            "wave4_trials": wave4.get("total_trials", 0),
            "wave4_passed": wave4.get("passed_all_gates", 0),
        },
        "live_selection": _live_selection(configs),
        "configs": [_config_summary(c) for c in configs],
        "registry": _registry_summary(trials),
        "wave4": wave4,
        "cleanroom_retest": _load_json(_RESULTS_DIR / "mt5_logic_retest.json", {}),
        "methodology": (
            "Research is read-only. A strategy is selected only from validated configs "
            "whose research-gate status survives. PROMISING is evidence to keep studying, "
            "not permission to trade; only a manual demo-confirm order can act on it today."
        ),
    }


@router.get("/hypotheses")
async def get_hypotheses() -> list[dict]:
    return [h.to_dict() for h in list_hypotheses(_HYPOTHESIS_REGISTRY_PATH, latest_only=True)]


@router.get("/hypotheses/{hypothesis_id}")
async def get_hypothesis_by_id(hypothesis_id: str) -> dict:
    hypothesis = get_hypothesis(hypothesis_id, _HYPOTHESIS_REGISTRY_PATH)
    if hypothesis is None:
        raise HTTPException(status_code=404, detail=f"No hypothesis with id {hypothesis_id!r}")
    return hypothesis.to_dict()


@router.get("/experiments")
async def get_experiments() -> list[dict]:
    return load_research_experiments(_EXPERIMENT_REGISTRY_PATH)


@router.get("/experiments/{experiment_id}")
async def get_experiment_by_id(experiment_id: str) -> dict:
    records = load_research_experiments(_EXPERIMENT_REGISTRY_PATH)
    match = next((r for r in records if r["experiment_id"] == experiment_id), None)
    if match is None:
        raise HTTPException(status_code=404, detail=f"No experiment with id {experiment_id!r}")
    return match


@router.get("/baseline")
async def get_baseline() -> dict:
    from app.research.baseline import FROZEN_BASELINE_HISTORICAL_REFERENCE, FROZEN_BASELINE_ID
    return {"baseline_id": FROZEN_BASELINE_ID, "historical_reference": FROZEN_BASELINE_HISTORICAL_REFERENCE}


@router.get("/candidates")
async def get_candidates() -> list[dict]:
    """
    Every StrategyCandidate on record — H1, H2, and the three breakout
    lookbacks as of Phase 10 Chunk 5 — with its verdict, research gate
    status, and research priority. Read-only: this endpoint cannot
    create, modify, or delete anything, and nothing behind it can
    place an order or reach a broker.
    """
    return [c.to_dict() for c in load_candidates(_CANDIDATE_REGISTRY_PATH)]


@router.get("/candidates/{candidate_id}")
async def get_candidate_by_id(candidate_id: str) -> dict:
    candidates = load_candidates(_CANDIDATE_REGISTRY_PATH)
    match = next((c for c in candidates if c.candidate_id == candidate_id), None)
    if match is None:
        raise HTTPException(status_code=404, detail=f"No candidate with id {candidate_id!r}")
    return match.to_dict()


@router.get("/families")
async def get_families() -> list[dict]:
    """
    Per-HypothesisType saturation summary, computed live from every
    on-record candidate (never cached/stale) — see family_saturation.py
    for exactly what SATURATED means and why.
    """
    candidates = load_candidates(_CANDIDATE_REGISTRY_PATH)
    summaries = [
        CandidateEvidenceSummary(
            candidate_id=c.candidate_id, family=c.family,
            verdict=Verdict(c.verdict) if c.verdict else Verdict.INCONCLUSIVE,
            experiment_count=len(c.experiment_ids), created_at=c.created_at,
        )
        for c in candidates
    ]
    saturation = compute_family_saturation(summaries)
    return [s.to_dict() for s in saturation.values()]
