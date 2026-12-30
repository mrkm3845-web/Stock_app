"""tools/daily_briefing.py の候補適格性・RR／飛び乗り判定の自動テスト（オフライン・API課金なし）。

実行例:
  uv run --offline --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.daily_briefing import evaluate_recommendation_candidate  # noqa: E402

BASE_POLICY = {
    "min_lot": 100,
    "reference_capital_jpy": 600000,
    "max_position_pct": 20,  # 100株上限 120,000円
    "max_per_sector": 1,
    "max_risk_per_trade_jpy": 3560,
}

SECTOR_COLORS = {
    "保険業": {"color": "green", "above_sma25_pct": 100.0},
    "銀行業": {"color": "red", "above_sma25_pct": 29.9},
    "情報・通信業": {"color": "green", "above_sma25_pct": 86.3},
    "化学": {"color": "green", "above_sma25_pct": 79.1},
}


class TestEvaluateRecommendationCandidate(unittest.TestCase):
    """新規候補のルール適合・飛び乗り警戒判定を検証する。"""

    def test_eligible_entry_candidate_near_entry_price(self):
        """最新セクターが緑で重複なし・入口付近なら適格かつ飛び乗り警戒なしになること。"""
        rec = {
            "code": "8766",
            "name": "東京海上ホールディングス",
            "sector": "保険業",
            "sector_color": "green",
            "sector_above_sma25_pct": 70.0,
            "verdict": "recommend",
            "price": 583.0,
            "entry_price": 581.0,
            "ai_sl_price": 566.0,
            "ai_tp_price": 618.0,
            "earnings_soon": False,
        }
        res = evaluate_recommendation_candidate(
            rec=rec,
            live_price=582.0,
            chg_pct=0.2,
            policy=BASE_POLICY,
            held_sector_counts={"情報・通信業": 1, "化学": 1},
            sector_colors_map=SECTOR_COLORS,
        )
        self.assertTrue(res["eligible"])
        self.assertFalse(res["chase_warning"])
        self.assertEqual(res["action_hint"], "エントリー候補")
        self.assertEqual(res["sector_above_sma25_pct"], 100.0)  # sector_colors.json 最新値優先
        self.assertEqual(res["live_risk_jpy"], 1600)
        self.assertGreaterEqual(res["live_rr"], 2.0)

    def test_chase_warning_when_gapped_up_and_rr_below_one(self):
        """推奨入口から大きく上に飛んでRR<1.0になったら押し目待ち（飛び乗り禁止）になること。"""
        rec = {
            "code": "8766",
            "name": "東京海上ホールディングス",
            "sector": "保険業",
            "verdict": "recommend",
            "price": 583.0,
            "entry_price": 581.0,
            "ai_sl_price": 566.0,
            "ai_tp_price": 618.0,
            "earnings_soon": False,
        }
        res = evaluate_recommendation_candidate(
            rec=rec,
            live_price=597.0,
            chg_pct=1.46,
            policy=BASE_POLICY,
            held_sector_counts={"情報・通信業": 1, "化学": 1},
            sector_colors_map=SECTOR_COLORS,
        )
        self.assertTrue(res["eligible"])
        self.assertTrue(res["chase_warning"])
        self.assertEqual(res["action_hint"], "押し目待ち（成行飛び乗り禁止）")
        self.assertLess(res["live_rr"], 1.0)
        self.assertGreaterEqual(res["live_dist_from_entry_pct"], 2.0)

    def test_block_sector_conflict_with_holding(self):
        """保有セクターと重複する候補（例: 情報・通信業のNTT）が見送りになること。"""
        rec = {
            "code": "9432",
            "name": "ＮＴＴ",
            "sector": "情報・通信業",
            "verdict": "watch",
            "price": 182.4,
            "entry_price": 182.0,
            "ai_sl_price": 176.5,
            "ai_tp_price": 195.0,
            "earnings_soon": False,
        }
        res = evaluate_recommendation_candidate(
            rec=rec,
            live_price=182.4,
            chg_pct=0.0,
            policy=BASE_POLICY,
            held_sector_counts={"情報・通信業": 1, "化学": 1},
            sector_colors_map=SECTOR_COLORS,
        )
        self.assertFalse(res["eligible"])
        self.assertTrue(res["sector_conflict_with_holding"])
        self.assertEqual(res["action_hint"], "見送り")
        self.assertTrue(any("保有セクター重複" in r for r in res["block_reasons"]))

    def test_block_red_sector_using_latest_sector_colors(self):
        """最新セクター色が赤（銀行業29.9%）のときは候補側が古くても見送りになること。"""
        rec = {
            "code": "8541",
            "name": "愛媛銀行",
            "sector": "銀行業",
            "sector_color": "yellow",  # 古い情報でも最新マップを優先
            "sector_above_sma25_pct": 31.0,
            "verdict": "recommend",
            "price": 1000.0,
            "entry_price": 1000.0,
            "ai_sl_price": 970.0,
            "ai_tp_price": 1080.0,
        }
        res = evaluate_recommendation_candidate(
            rec=rec,
            live_price=1000.0,
            chg_pct=0.0,
            policy=BASE_POLICY,
            held_sector_counts={},
            sector_colors_map=SECTOR_COLORS,
        )
        self.assertFalse(res["eligible"])
        self.assertEqual(res["sector_color"], "red")
        self.assertEqual(res["sector_above_sma25_pct"], 29.9)
        self.assertTrue(any("赤セクター" in r for r in res["block_reasons"]))

    def test_block_budget_earnings_and_risk_exceeded(self):
        """100株予算超過・決算直前・想定損失超過がすべて検出されること。"""
        rec = {
            "code": "6532",
            "name": "ベイカレント",
            "sector": "化学",
            "verdict": "recommend",
            "price": 15650.0,
            "entry_price": 15300.0,
            "ai_sl_price": 14850.0,
            "ai_tp_price": 16200.0,
            "earnings_soon": True,
        }
        res = evaluate_recommendation_candidate(
            rec=rec,
            live_price=15650.0,
            chg_pct=0.5,
            policy=BASE_POLICY,
            held_sector_counts={},
            sector_colors_map=SECTOR_COLORS,
        )
        self.assertFalse(res["eligible"])
        self.assertFalse(res["within_budget"])
        self.assertTrue(any("100株予算超過" in r for r in res["block_reasons"]))
        self.assertTrue(any("決算5営業日前以内" in r for r in res["block_reasons"]))
        self.assertTrue(any("想定損失超過" in r for r in res["block_reasons"]))


if __name__ == "__main__":
    unittest.main()
