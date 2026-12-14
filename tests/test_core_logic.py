"""Stock_app 中核ロジックの最小自動テスト（オフライン・API課金なし）。

対象:
- common/features.py: v3スコア非線形減点、価格帯フィルター、過熱度別エントリー判定
- tools/check_strategy_plan.py: 保有OCO判定（同日損切優先）、監視到達判定と寄り付き前誤判定防止、セクター10銘柄未満ガード

実行例:
  uv run --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.features import (  # noqa: E402
    compute_entry_plan,
    compute_technical_score,
    is_price_excluded,
)
from tools.check_strategy_plan import (  # noqa: E402
    breadth_for,
    check_conditions,
    evaluate_position,
    evaluate_watch,
)

JST = timezone(timedelta(hours=9))

V3_PARAMS = {
    "score_weights": {
        "sma200_slope": 30,
        "pos_52w": 25,
        "liquidity": 20,
        "dist_sma200": 15,
        "ret_120d": 10,
    },
    "price_filter": {
        "enabled": True,
        "min_price": 0,
        "max_price": 1200,
    },
    "entry_guard": {
        "dist_sma25_moderate": 18.0,
        "dist_sma25_strong": 30.0,
        "dist_sma25_extreme": 45.0,
        "rsi_watch": 75.0,
        "rsi_hot": 80.0,
        "ret5_watch": 20.0,
        "ret5_hot": 30.0,
        "pullback_atr_shallow": 0.5,
        "pullback_atr_deep": 1.0,
        "pullback_wait_days": 10,
        "probe_wait_days": 3,
    },
}


class TestCoreFeatures(unittest.TestCase):
    """common/features.py の主要ロジック検証。"""

    def test_v3_score_nonlinear_taper(self):
        """v3スコアが満点条件で100.0になり、乖離・120日リターン行き過ぎで減点されること。"""
        base_feat = {
            "pos_52w": [1.0],
            "sma200_slope": [0.10],
            "dist_sma200": [0.25],  # +20%〜+40%は満点帯
            "ret_120d": [0.80],     # +60%〜+120%は満点帯
            "avg_val_5d": [10_000_000.0],  # 10B円相当（千円単位で1e7 -> log10=7.0 -> 満点）
        }
        self.assertEqual(compute_technical_score(base_feat, V3_PARAMS), 100.0)

        # dist_sma200=+100%以上は floor=0.3（15 * 0.3 = 4.5点、つまり -10.5点）
        extended_dist = dict(base_feat, dist_sma200=[1.20])
        self.assertAlmostEqual(compute_technical_score(extended_dist, V3_PARAMS), 89.5, places=1)

        # ret_120d=+300%以上は floor=0.3（10 * 0.3 = 3.0点、つまり -7.0点）
        extended_ret = dict(base_feat, ret_120d=[3.50])
        self.assertAlmostEqual(compute_technical_score(extended_ret, V3_PARAMS), 93.0, places=1)

    def test_is_price_excluded_boundaries(self):
        """価格レンジ（1,200円以下）の境界値とCLI上書きが正しく動くこと。"""
        self.assertFalse(is_price_excluded(1200, V3_PARAMS))
        self.assertTrue(is_price_excluded(1201, V3_PARAMS))

        disabled_params = {"price_filter": {"enabled": False, "min_price": 0, "max_price": 1200}}
        self.assertFalse(is_price_excluded(5000, disabled_params))
        # 引数で max_price を指定すると設定がOFFでも有効化される
        self.assertTrue(is_price_excluded(1201, disabled_params, max_price=1200))
        self.assertFalse(is_price_excluded(1200, disabled_params, max_price=1200))

    def test_compute_entry_plan_overheat_levels(self):
        """過熱度 low/moderate/strong/extreme に応じてエントリー種別が切り替わること。"""
        base_ctx = {"price": 1000.0, "atr14": 40.0, "sma5": 990.0, "sma25": 950.0, "rsi14": 60.0, "ret_5d_pct": 5.0}

        low = compute_entry_plan(dict(base_ctx, dist_sma25_pct=5.0), V3_PARAMS)
        self.assertEqual(low["overheat_level"], "low")
        self.assertEqual(low["suggested_entry_type"], "breakout_chase")

        mod = compute_entry_plan(dict(base_ctx, dist_sma25_pct=20.0), V3_PARAMS)
        self.assertEqual(mod["overheat_level"], "moderate")
        self.assertEqual(mod["suggested_entry_type"], "pullback_wait")
        self.assertGreaterEqual(mod["entry_zone_low"], 950)

        strong = compute_entry_plan(dict(base_ctx, dist_sma25_pct=32.0), V3_PARAMS)
        self.assertEqual(strong["overheat_level"], "strong")
        self.assertEqual(strong["suggested_entry_type"], "probe_only")

        extreme = compute_entry_plan(dict(base_ctx, dist_sma25_pct=50.0), V3_PARAMS)
        self.assertEqual(extreme["overheat_level"], "extreme")
        self.assertEqual(extreme["suggested_entry_type"], "wait")


class TestStrategyPlanChecks(unittest.TestCase):
    """tools/check_strategy_plan.py の判定ロジック検証。"""

    def setUp(self):
        self.now = datetime(2026, 12, 15, 15, 30, tzinfo=JST)
        self.meta_on = {"regime": {"close": 3000.0, "sma": 2800.0, "risk_on": True}}
        self.meta_off = {"regime": {"close": 2700.0, "sma": 2800.0, "risk_on": False}}

    def test_evaluate_position_stop_tp_and_same_day_priority(self):
        """保有OCO判定で損切・利確・同日両到達（損切優先）・期限到達が正しく判定されること。"""
        item = {"stop": 950, "take_profit": 1150, "max_hold_until": "2026-12-25"}

        # 通常保有
        st, *_ = evaluate_position(item, {"price": 1030, "high": 1050, "low": 1010}, self.now, near_pct=2.0)
        self.assertEqual(st, "hold")

        # 損切到達
        st, *_ = evaluate_position(item, {"price": 960, "high": 1000, "low": 945}, self.now, near_pct=2.0)
        self.assertEqual(st, "stop_hit")

        # 利確到達
        st, *_ = evaluate_position(item, {"price": 1140, "high": 1160, "low": 1050}, self.now, near_pct=2.0)
        self.assertEqual(st, "tp_hit")

        # 同日に損切・利確の両到達 → 損切優先
        st, *_ = evaluate_position(item, {"price": 1050, "high": 1160, "low": 940}, self.now, near_pct=2.0)
        self.assertEqual(st, "stop_hit")

        # 最大保有日到達
        late = datetime(2026, 12, 25, 15, 30, tzinfo=JST)
        st, *_ = evaluate_position(item, {"price": 1030, "high": 1040, "low": 1010}, late, near_pct=2.0)
        self.assertEqual(st, "max_hold")

    def test_evaluate_watch_pullback_and_morning_guard(self):
        """押し目到達・同日損切・条件NG・寄り付き前誤到達防止（allow_trigger=False）を検証。"""
        item = {
            "code": "7282",
            "trigger_type": "pullback",
            "entry_price": 1000,
            "stop": 950,
            "take_profit": 1150,
            "wait_until": "2026-12-20",
            "conditions": ["market_risk_on"],
        }

        # 通常到達（条件OK）
        st, *_ = evaluate_watch(
            item, {"price": 1010, "high": 1030, "low": 995}, self.now, 2.0, [], self.meta_on, {}
        )
        self.assertEqual(st, "triggered")

        # 寄り付き前ガード（2026-12-04バグ再発防止）：allow_trigger=Falseなら前日安値でも誤到達しない
        st, *_ = evaluate_watch(
            item, {"price": 1050, "high": 1060, "low": 995}, self.now, 2.0, [], self.meta_on, {}, allow_trigger=False
        )
        self.assertEqual(st, "waiting")

        # 同日に入口と損切へ同時到達
        st, *_ = evaluate_watch(
            item, {"price": 960, "high": 1020, "low": 945}, self.now, 2.0, [], self.meta_on, {}
        )
        self.assertEqual(st, "triggered_then_stop")

        # 到達したが地合いリスクオフでブロック
        st, *_ = evaluate_watch(
            item, {"price": 1010, "high": 1030, "low": 995}, self.now, 2.0, [], self.meta_off, {}
        )
        self.assertEqual(st, "blocked")

    def test_sector_breadth_low_sample_guard(self):
        """10銘柄未満のセクターは参考外（low_sample=True）として sector_ok がNGになること。"""
        small_hist = [
            {"code": str(1000 + i), "price": 1000, "sector": "テスト業種", "ctx": {"dist_sma25_pct": 5.0}}
            for i in range(9)
        ]
        b = breadth_for(small_hist, "テスト業種")
        self.assertEqual(b["n"], 9)
        self.assertTrue(b["low_sample"])

        ok, reasons = check_conditions(
            {"code": "1000", "conditions": ["sector_ok"]}, small_hist, self.meta_on, {}
        )
        self.assertFalse(ok)
        self.assertTrue(any("銘柄数が少ない" in r for r in reasons))


if __name__ == "__main__":
    unittest.main()
