"""東証営業日判定およびDiscord通知の3層ポリシー（単一情報源）。

Stock_app 内の全スクリプト（main8.py / daily_briefing.py / check_strategy_plan.py /
weekly_review.py）で共通利用する営業日判定と通知可否判定を一元管理する。

通知の3層:
  1. TSE_BUSINESS_DAY_ONLY      : 東証営業日のみ通知（日次ブリーフィング・AI推奨・作戦トリガー監視）
  2. WEEKLY_WITH_BUSINESS_DAYS  : 当該週（月〜金）に東証営業日が1日以上あるときのみ通知（週次レビュー）
  3. ALWAYS                     : 市場営業日に関係なく常時通知（作戦台帳の更新push・手動強制実行）
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Callable, Optional, Union

JST = timezone(timedelta(hours=9))
DateLike = Union[date, datetime, str, None]

_JPX_CALENDAR = None
_JPX_CALENDAR_UNAVAILABLE = False


class NotificationTier(str, Enum):
    """市場営業日に応じたDiscord通知の層別ポリシー。"""

    TSE_BUSINESS_DAY_ONLY = "tse_business_day_only"
    WEEKLY_WITH_BUSINESS_DAYS = "weekly_with_business_days"
    ALWAYS = "always"


@dataclass(frozen=True)
class NotificationDecision:
    """通知可否の判定結果。"""

    should_notify: bool
    tier: NotificationTier
    reason: str
    target_date: date


def normalize_jst_date(target: DateLike = None) -> date:
    """日付入力を date 型（未指定時はJSTの当日）へ正規化する。"""
    if target is None:
        return datetime.now(JST).date()
    if isinstance(target, datetime):
        if target.tzinfo is not None:
            return target.astimezone(JST).date()
        return target.date()
    if isinstance(target, date):
        return target
    text = str(target).strip()
    if len(text) >= 10:
        text = text[:10]
    return date.fromisoformat(text)


def _is_fixed_tse_holiday(d: date) -> bool:
    """東証の固定休場日（土日および年末年始 12/31〜1/3）を判定する。"""
    if d.weekday() >= 5:
        return True
    if (d.month == 12 and d.day == 31) or (d.month == 1 and d.day <= 3):
        return True
    return False


def _get_jpx_calendar():
    """pandas_market_calendars の JPX カレンダーを遅延ロードしてキャッシュする。"""
    global _JPX_CALENDAR, _JPX_CALENDAR_UNAVAILABLE
    if _JPX_CALENDAR is not None:
        return _JPX_CALENDAR
    if _JPX_CALENDAR_UNAVAILABLE:
        return None
    try:
        import pandas_market_calendars as mcal

        _JPX_CALENDAR = mcal.get_calendar("JPX")
        return _JPX_CALENDAR
    except Exception:  # noqa: BLE001
        _JPX_CALENDAR_UNAVAILABLE = True
        return None


def is_tse_business_day(target: DateLike = None) -> bool:
    """指定日が東証（JPX）の営業日かを判定する。

    - 土日・年末年始（12/31〜1/3）は確実に False。
    - pandas_market_calendars が利用可能な場合は JPX カレンダーで祝日・特別休場も判定。
    - ライブラリ未導入時のみ、平日（固定休場日以外）を True とする安全側フォールバック。
    """
    try:
        d = normalize_jst_date(target)
    except Exception:  # noqa: BLE001
        return True

    if _is_fixed_tse_holiday(d):
        return False

    cal = _get_jpx_calendar()
    if cal is None:
        return True

    try:
        iso = d.isoformat()
        days = cal.valid_days(start_date=iso, end_date=iso)
        return len(days) > 0
    except Exception:  # noqa: BLE001
        return True


def previous_tse_business_day(target: DateLike = None, max_lookback_days: int = 15) -> date:
    """指定日の直前の東証営業日を返す。"""
    d = normalize_jst_date(target) - timedelta(days=1)
    for _ in range(max_lookback_days):
        if is_tse_business_day(d):
            return d
        d -= timedelta(days=1)
    return d


def count_tse_business_days_in_week(
    target: DateLike = None,
    *,
    is_open_fn: Optional[Callable[[date], bool]] = None,
) -> int:
    """指定日を含む週（月〜金）の東証営業日数を返す。"""
    d = normalize_jst_date(target)
    monday = d - timedelta(days=d.weekday())
    checker = is_open_fn or is_tse_business_day
    return sum(1 for offset in range(5) if checker(monday + timedelta(days=offset)))


def has_tse_business_day_in_week(
    target: DateLike = None,
    *,
    is_open_fn: Optional[Callable[[date], bool]] = None,
) -> bool:
    """指定日を含む週（月〜金）に東証営業日が1日以上あるかを返す。"""
    return count_tse_business_days_in_week(target, is_open_fn=is_open_fn) > 0


def evaluate_notification_policy(
    tier: NotificationTier,
    target: DateLike = None,
    *,
    force: bool = False,
    week_business_days: Optional[int] = None,
    is_open_fn: Optional[Callable[[date], bool]] = None,
) -> NotificationDecision:
    """通知層と対象日から、Discord通知を行うべきかを判定する。"""
    d = normalize_jst_date(target)

    if force:
        return NotificationDecision(
            should_notify=True,
            tier=tier,
            reason=f"強制実行指定のため通知（対象日: {d.isoformat()} / 層: {tier.value}）",
            target_date=d,
        )

    if tier == NotificationTier.ALWAYS:
        return NotificationDecision(
            should_notify=True,
            tier=tier,
            reason=f"常時通知層のため通知（対象日: {d.isoformat()}）",
            target_date=d,
        )

    if tier == NotificationTier.TSE_BUSINESS_DAY_ONLY:
        checker = is_open_fn or is_tse_business_day
        if checker(d):
            return NotificationDecision(
                should_notify=True,
                tier=tier,
                reason=f"{d.isoformat()} は東証営業日のため通知",
                target_date=d,
            )
        return NotificationDecision(
            should_notify=False,
            tier=tier,
            reason=f"{d.isoformat()} は東証休場日のため通知スキップ",
            target_date=d,
        )

    if tier == NotificationTier.WEEKLY_WITH_BUSINESS_DAYS:
        biz_days = (
            week_business_days
            if week_business_days is not None
            else count_tse_business_days_in_week(d, is_open_fn=is_open_fn)
        )
        if biz_days > 0:
            return NotificationDecision(
                should_notify=True,
                tier=tier,
                reason=f"{d.isoformat()} の週は東証営業日 {biz_days} 日のため週次通知",
                target_date=d,
            )
        return NotificationDecision(
            should_notify=False,
            tier=tier,
            reason=f"{d.isoformat()} の週は東証営業日 0 日のため週次通知スキップ",
            target_date=d,
        )

    return NotificationDecision(
        should_notify=True,
        tier=tier,
        reason=f"未定義の層({tier})のため安全側で通知",
        target_date=d,
    )
