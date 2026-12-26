"""東証営業日判定・3層通知ポリシーの自動テスト（オフライン完結）。

実行例:
  uv run --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.market_calendar import (  # noqa: E402
    NotificationTier,
    count_tse_business_days_in_week,
    evaluate_notification_policy,
    has_tse_business_day_in_week,
    is_tse_business_day,
)
from tools.check_strategy_plan import market_time  # noqa: E402

JST = timezone(timedelta(hours=9))


class TestMarketCalendarAndNotificationTiers(unittest.TestCase):
    """common/market_calendar.py と各スクリプトの通知層別ロジックを検証する。"""

    def test_fixed_tse_holidays(self):
        """土日および東証の固定年末年始（12/31〜1/3）が確実に休場扱いになること。"""
        # 土日（2026-12-26 土, 2026-12-27 日）
        self.assertFalse(is_tse_business_day(date(2026, 12, 26)))
        self.assertFalse(is_tse_business_day(date(2026, 12, 27)))
        # 年末年始（平日であっても 12/31〜1/3 は休場）
        self.assertFalse(is_tse_business_day("2026-12-31"))  # 木
        self.assertFalse(is_tse_business_day("2027-01-01"))  # 金
        self.assertFalse(is_tse_business_day("2026-01-02"))  # 金
        self.assertFalse(is_tse_business_day("2025-01-03"))  # 金

    def test_tier1_tse_business_day_only(self):
        """層1（東証営業日のみ）は営業日のみ通知し、休場日はスキップ・forceで上書きできること。"""
        # 営業日（モック）
        d_open = evaluate_notification_policy(
            NotificationTier.TSE_BUSINESS_DAY_ONLY,
            date(2026, 12, 24),
            is_open_fn=lambda _: True,
        )
        self.assertTrue(d_open.should_notify)

        # 平日祝日（モックで休場）
        d_holiday = evaluate_notification_policy(
            NotificationTier.TSE_BUSINESS_DAY_ONLY,
            date(2026, 11, 23),
            is_open_fn=lambda _: False,
        )
        self.assertFalse(d_holiday.should_notify)

        # 強制実行（force=True）なら休場日でも通知可
        d_force = evaluate_notification_policy(
            NotificationTier.TSE_BUSINESS_DAY_ONLY,
            date(2026, 11, 23),
            force=True,
            is_open_fn=lambda _: False,
        )
        self.assertTrue(d_force.should_notify)

    def test_tier2_weekly_with_business_days(self):
        """層2（週次まとめ）は当該週に営業日が1日以上あるときのみ通知し、0日週はスキップすること。"""
        # 5日すべて休場の週を想定
        all_closed = lambda _: False
        self.assertEqual(count_tse_business_days_in_week(date(2026, 12, 26), is_open_fn=all_closed), 0)
        self.assertFalse(has_tse_business_day_in_week(date(2026, 12, 26), is_open_fn=all_closed))

        d_skip = evaluate_notification_policy(
            NotificationTier.WEEKLY_WITH_BUSINESS_DAYS,
            date(2026, 12, 26),
            is_open_fn=all_closed,
        )
        self.assertFalse(d_skip.should_notify)

        # 1日だけ営業日がある週（例: 金曜のみ開いている週）
        one_open = lambda d: d.weekday() == 4
        self.assertEqual(count_tse_business_days_in_week(date(2026, 12, 26), is_open_fn=one_open), 1)
        d_ok = evaluate_notification_policy(
            NotificationTier.WEEKLY_WITH_BUSINESS_DAYS,
            date(2026, 12, 26),
            is_open_fn=one_open,
        )
        self.assertTrue(d_ok.should_notify)

    def test_tier3_always_notifies_on_holidays(self):
        """層3（常時通知）は土日・年末年始でも常に通知可となること。"""
        d_sat = evaluate_notification_policy(NotificationTier.ALWAYS, date(2026, 12, 26))
        d_newyear = evaluate_notification_policy(NotificationTier.ALWAYS, date(2027, 1, 1))
        self.assertTrue(d_sat.should_notify)
        self.assertTrue(d_newyear.should_notify)

    def test_check_strategy_plan_market_time_respects_holidays(self):
        """作戦トリガー監視の market_time が平日祝日・年末年始で False を返すこと。"""
        # 2026-12-31（木）16:00 JST は固定休場日のため eod でも False
        self.assertFalse(market_time(datetime(2026, 12, 31, 16, 0, tzinfo=JST), "eod"))
        self.assertFalse(market_time(datetime(2026, 12, 31, 10, 0, tzinfo=JST), "intraday"))

        # 平日祝日（is_tse_business_day が False を返す日）は eod/intraday ともに False
        with patch("tools.check_strategy_plan.is_tse_business_day", return_value=False):
            self.assertFalse(market_time(datetime(2026, 11, 23, 17, 17, tzinfo=JST), "eod"))
            self.assertFalse(market_time(datetime(2026, 11, 23, 12, 15, tzinfo=JST), "intraday"))

        # 東証営業日（True）なら時間帯通り判定される
        with patch("tools.check_strategy_plan.is_tse_business_day", return_value=True):
            self.assertTrue(market_time(datetime(2026, 12, 24, 17, 17, tzinfo=JST), "eod"))
            self.assertFalse(market_time(datetime(2026, 12, 24, 14, 0, tzinfo=JST), "eod"))
            self.assertTrue(market_time(datetime(2026, 12, 24, 12, 15, tzinfo=JST), "intraday"))


if __name__ == "__main__":
    unittest.main()
