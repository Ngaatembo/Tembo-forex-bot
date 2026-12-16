"""Phase 3 (backtest-only): validated exits vs the TP1 partial variant.

Same entries, same bars, two exit stacks:
  A) Validated exits (current Phase 1 live policy).
  B) TP1 ladder: 50% banked at +1R, remainder on the validated exit with
     its stop moved to breakeven+costs once leg A fills. Each leg pays
     the full round-trip cost (two tickets = two spreads).

Runs the existing clean-room simulators (no new entries, no live effect)
and writes research/results/exit_variant_comparison.json. Adopting the
variant live is a separate owner decision after seeing these numbers.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.exit_variant import summarise_rs, variant_r  # noqa: E402
from app.research.trial_registry import REPO_ROOT  # noqa: E402
from scripts.run_mt5_logic_retest import load, simulate_donchian, simulate_session  # noqa: E402
from scripts.run_step1_validation_harness import COSTS  # noqa: E402


def _compare(label: str, instrument: str, trades, highs, lows) -> dict:
    rt = COSTS[instrument]["spread"] + 2 * COSTS[instrument]["slippage"]
    validated_rs = [float(t["net_r"]) for t in trades]
    variant_rs = [
        variant_r(t, highs, lows, rt_cost_r=rt / float(t["risk_dist"]))
        for t in trades
    ]
    return {
        "setup": label,
        "instrument": instrument,
        "validated": summarise_rs(validated_rs),
        "tp1_ladder": summarise_rs(variant_rs),
    }


def main() -> dict:
    results = []

    ts, o, h, l, c = load("XAUUSD.csv")
    results.append(_compare("donchian_24_12_ema200", "XAU/USD",
                            simulate_donchian(ts, o, h, l, c, "XAU/USD"), h, l))

    ts2, o2, h2, l2, c2 = load("USDJPY.csv")
    session_trades = simulate_session(
        ts2, o2, h2, l2, c2, "USD/JPY",
        range_start=2, buffer_atr=0.0, sl_atr=1.25, trail_atr=3.0, skip_monday=True,
    )
    results.append(_compare("session_v3turbo", "USD/JPY", session_trades, h2, l2))

    out = {
        "experiment": "exit_variant_comparison",
        "variant": "50% at +1R (TP1), remainder validated exit with BE+costs stop after fill",
        "assumptions": [
            "each leg pays the full round-trip cost (two tickets, two spreads)",
            "pessimistic intrabar ordering: breakeven breach on the TP fill bar counts",
            "TP fills only on bars before the validated exit bar",
            "same entries as the validated simulation; prices exogenous",
        ],
        "setups": results,
    }
    out_path = REPO_ROOT / "research" / "results" / "exit_variant_comparison.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=1), encoding="utf-8")

    for r in results:
        v, t = r["validated"], r["tp1_ladder"]
        print(f"== {r['setup']} ({r['instrument']}) trades={v['trades']}")
        print(f"   validated : PF {v['profit_factor']} exp {v['expectancy_r']}R "
              f"comp {v['compounded_pct']}% maxDD {v['max_dd_pct']}% win {v['win_rate']}")
        print(f"   TP1 ladder: PF {t['profit_factor']} exp {t['expectancy_r']}R "
              f"comp {t['compounded_pct']}% maxDD {t['max_dd_pct']}% win {t['win_rate']}")
    print(f"wrote {out_path}")
    return out


if __name__ == "__main__":
    main()
