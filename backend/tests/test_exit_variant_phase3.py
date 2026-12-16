"""Phase 3 exit-variant maths tests (pure, synthetic bars)."""

from app.exit_variant import summarise_rs, variant_r


def _trade(dir_=1, entry_idx=2, exit_idx=8, entry=100.0, risk=10.0, net_r=2.48):
    return {"dir": dir_, "entry_idx": entry_idx, "exit_idx": exit_idx,
            "entry_px": entry, "exit_px": entry + dir_ * risk * (net_r + 0.02),
            "risk_dist": risk, "net_r": net_r}


def test_no_tp_no_change():
    # highs never reach +1R (110)
    highs = [101.0] * 12
    lows = [99.0] * 12
    assert variant_r(_trade(), highs, lows, rt_cost_r=0.02) == 2.48


def test_tp_hit_remainder_rides():
    highs = [101.0, 101.0, 101.0, 111.0, 105.0, 106.0, 107.0, 108.0] + [101.0] * 4
    lows = [99.0, 99.0, 99.0, 100.5, 101.0, 101.0, 101.0, 101.0] + [99.0] * 4
    # A: +1R gross - 0.02 cost = 0.98. B rides: gross 2.50 - 0.02 = 2.48.
    v = variant_r(_trade(), highs, lows, rt_cost_r=0.02)
    assert abs(v - (0.5 * 0.98 + 0.5 * 2.48)) < 1e-9


def test_be_breach_after_fill_scratches_remainder():
    highs = [101.0, 101.0, 101.0, 111.0, 105.0, 106.0, 107.0, 108.0] + [101.0] * 4
    lows = [99.0, 99.0, 99.0, 100.5, 100.1, 101.0, 101.0, 101.0] + [99.0] * 4
    # BE = 100 + 0.02*10 = 100.2; bar4 low 100.1 breaches -> B nets 0.
    v = variant_r(_trade(), highs, lows, rt_cost_r=0.02)
    assert abs(v - 0.5 * 0.98) < 1e-9


def test_short_mirror():
    t = _trade(dir_=-1, entry=100.0, net_r=1.48)
    highs = [101.0] * 12
    lows = [99.0, 99.0, 99.0, 89.0, 95.0, 94.0, 93.0, 92.0] + [99.0] * 4
    highs[3] = 99.5
    # A fills at 90 (+1R down). BE = 100 - 0.2 = 99.8; lows stay <=99.5? bar3 high 99.5 < 99.8 no breach;
    # later highs 101 breach BE -> B = 0. blended = 0.5*0.98 + 0.
    v = variant_r(t, highs, lows, rt_cost_r=0.02)
    assert abs(v - 0.49) < 1e-9


def test_summarise_rs():
    s = summarise_rs([1.0, -1.0, 2.0])
    assert s["trades"] == 3
    assert s["profit_factor"] == 3.0
    assert abs(s["expectancy_r"] - (2.0 / 3.0)) < 0.001
    assert summarise_rs([])["trades"] == 0
