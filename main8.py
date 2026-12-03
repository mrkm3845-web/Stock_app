"""
Stock_app/main8.py
割安優良株＆スイング 統合スクリーナー（一本化版）

main6（全銘柄ファンダメンタル網羅・バリュー+スイング）と
main7（技術スコア + AI戦略提言）を統合した単一エントリポイント。

出力（docs/ 配下を単一情報源に統合）:
  - docs/history/{date}.json / latest.json   統合レコード（全銘柄、スコア付き）
  - docs/history/dates.json / meta.json      日付一覧 / データ鮮度メタ
  - docs/recommendations.json                AI付きおすすめ（--ai 実行時）
  - docs/recommendations_technical.json      技術スコアのみのおすすめ
  - docs/picks/{date}.json                   日次ピックのスナップショット（週次答え合わせ用）
  - docs/ai_analysis/{date}.json             AI応答生キャッシュ
  - docs/ai_strategy_latest.json             銘柄別最新AI戦略インデックス
  - data/stocks.db                           ファンダメンタル・キャッシュ
"""

import argparse
import gzip
import io
import json
import logging
import math
import os
import re
import sqlite3
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import numpy as np
import pandas as pd
import requests
import yfinance as yf

# yfinance 内部の Yahoo Finance 401/429（レート制限等）は想定内のため、ログを抑制してノイズを防ぐ
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common.config import load_strategy_params  # noqa: E402
from common import features as F  # noqa: E402
from common import patterns as PAT  # noqa: E402
from common.persona import PERSONA_JA  # noqa: E402
from common.version import PROMPT_VERSION, SCORE_VERSION, SCORE_EXPERIMENT  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
PRICE_CACHE = os.path.join(DATA_DIR, "price_cache")
DOCS_DIR = os.path.join(BASE_DIR, "docs")
HISTORY_DIR = os.path.join(DOCS_DIR, "history")
DB_PATH = os.path.join(DATA_DIR, "stocks.db")
RECOMMENDATIONS_PATH = os.path.join(DOCS_DIR, "recommendations.json")
TECHNICAL_REC_PATH = os.path.join(DOCS_DIR, "recommendations_technical.json")
AI_LATEST_PATH = os.path.join(DOCS_DIR, "ai_strategy_latest.json")
AI_ANALYSIS_DIR = os.path.join(DOCS_DIR, "ai_analysis")
PICKS_DIR = os.path.join(DOCS_DIR, "picks")
SECTOR_COLORS_PATH = os.path.join(DOCS_DIR, "sector_colors.json")

# テスト用オフライン実行（既定OFF）。ネットワークを使わずローカルキャッシュのみで動かす。
OFFLINE = False
OFFLINE_PRICE_CACHE = os.path.join(BASE_DIR, "back_tester", "data", "backtest_cache")
EARNINGS_PATH = os.path.join(DOCS_DIR, "earnings.json")
# 決算接近の警告とみなす日数（保有上限に合わせる）
EARNINGS_HORIZON_DAYS = 14

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")

JST = timezone(timedelta(hours=9))
# SMA200（200営業日）を機能させるため、余裕を持って約400暦日（≈270営業日）を取得する
PRICE_DAYS = 400


def _jst_now():
    return datetime.now(JST)


def get_target_date_str():
    """実行日付（トレーディングデー）を日本時間基準で返す。

    15:30（大引け）より前は「前営業日」を対象にする。
    日中に実行しても当日の途中の足を確定値として保存しないためのガード。
    当日の現在値が必要な場面は tools/check_strategy_plan.py（yfinance）を使う。
    """
    now = _jst_now()
    if (now.hour, now.minute) >= (15, 30):
        return now.strftime("%Y-%m-%d")
    day = now.date() - timedelta(days=1)
    for _ in range(10):
        if is_market_open_day(day.isoformat()):
            return day.strftime("%Y-%m-%d")
        day -= timedelta(days=1)
    return day.strftime("%Y-%m-%d")


_MARKET_CAL = None


def is_market_open_day(date_str):
    """date_str が日本の取引所の営業日（土日祝・取引所休場でない）かを判定する。

    判定できない場合（カレンダー未導入・通信不要のローカル判定のみ）は、
    データ欠損を避けるため安全側で True（営業日扱い）を返す。
    """
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date()
    except Exception:
        return True
    if d.weekday() >= 5:  # 土日
        return False
    global _MARKET_CAL
    try:
        import pandas_market_calendars as mcal
        if _MARKET_CAL is None:
            _MARKET_CAL = mcal.get_calendar("JPX")
        days = _MARKET_CAL.valid_days(start_date=date_str, end_date=date_str)
        return len(days) > 0
    except Exception:
        return True


# ---------------------------------------------------------------- JPX銘柄リスト
def _stock_list_from_db(markets=None):
    """ローカルDB（data/stocks.db）から銘柄リストを復元する（オフライン用）。"""
    if not os.path.exists(DB_PATH):
        return []
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT DISTINCT code, name, market, sector FROM daily_stocks")
        rows = c.fetchall()
        conn.close()
        records = [{"コード": r[0], "銘柄名": r[1], "市場・商品区分": r[2], "33業種区分": r[3]} for r in rows]
        if markets:
            records = [r for r in records if any(m in (r.get("市場・商品区分") or "") for m in markets)]
        if records:
            print(f">> ローカルDBから銘柄リスト復元: {len(records)} 銘柄")
        return records
    except Exception:
        return []


def fetch_jpx_stock_list(markets):
    if OFFLINE:
        return _stock_list_from_db(markets)
    page_url = "https://www.jpx.co.jp/markets/statistics-equities/misc/01.html"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    excel_url = None
    try:
        res = requests.get(page_url, headers=headers, timeout=30)
        if res.status_code == 200:
            match = re.search(r'href="([^"]+data_j\.xls[x]?)"', res.text)
            if match:
                rel_url = match.group(1)
                excel_url = "https://www.jpx.co.jp" + rel_url if rel_url.startswith("/") else rel_url
    except Exception as e:
        print(f">> JPX案内ページ取得エラー: {e}")

    if not excel_url:
        excel_url = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xls"

    try:
        res = requests.get(excel_url, headers=headers, timeout=30)
        if res.status_code == 200 and not res.content.startswith(b"<!DOCTYPE") and not res.content.startswith(b"<html"):
            try:
                df = pd.read_excel(io.BytesIO(res.content), engine="xlrd")
            except Exception:
                df = pd.read_excel(io.BytesIO(res.content), engine="openpyxl")

            df = df[["コード", "銘柄名", "市場・商品区分", "33業種区分"]]
            df["コード"] = df["コード"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
            pattern = "|".join(markets)
            records = df[df["市場・商品区分"].str.contains(pattern, na=False)].to_dict("records")
            if records:
                print(f">> JPX銘柄リスト取得成功: {len(records)} 銘柄")
                return records
    except Exception as e:
        print(f">> 最新Excelダウンロード/解析エラー: {e}")

    print(">> ⚠️ JPX障害のため、緊急用としてローカルDBから銘柄リストを復元します...")
    if os.path.exists(DB_PATH):
        try:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("SELECT DISTINCT code, name, market, sector FROM daily_stocks")
            rows = c.fetchall()
            conn.close()
            if rows:
                records = [{"コード": r[0], "銘柄名": r[1], "市場・商品区分": r[2], "33業種区分": r[3]} for r in rows]
                print(f">> 緊急用DB復元完了: {len(records)} 銘柄")
                return records
        except Exception:
            pass
    return []


def market_label(s_info):
    m = s_info.get("市場・商品区分", "")
    if "プライム" in m:
        return "プライム"
    if "スタンダード" in m:
        return "スタンダード"
    return m


# ---------------------------------------------------------------- 価格データ（増分キャッシュ）
def download_ohlcv_batch(codes, stock_dfs, start_date):
    print(f">> {len(codes)} 銘柄の日足を一括取得中...")
    batch_size = 100
    downloaded = 0
    for i in range(0, len(codes), batch_size):
        batch = codes[i:i + batch_size]
        tickers = [f"{c}.T" for c in batch]
        try:
            data = yf.download(tickers, start=start_date, group_by="ticker", auto_adjust=True, progress=False, threads=True)
            for c in batch:
                try:
                    sym = f"{c}.T"
                    if sym in data.columns.levels[0]:
                        df = data[sym].dropna(how="all")[["Open", "High", "Low", "Close", "Volume"]].dropna()
                        if len(df) >= 25:
                            df.index = pd.to_datetime(df.index).tz_localize(None)
                            df.to_csv(os.path.join(PRICE_CACHE, f"{c}.csv"))
                            stock_dfs[c] = df
                            downloaded += 1
                except Exception:
                    pass
        except Exception as e:
            print(f"Batch download error: {e}")
    print(f">> 一括取得完了: {downloaded} 銘柄")
    return downloaded


def fetch_ohlcv_all(codes):
    """価格データをキャッシュ付きで取得。1日1回だけ全更新、残りはキャッシュ。"""
    if OFFLINE:
        stock_dfs = {}
        for code in codes:
            f = os.path.join(OFFLINE_PRICE_CACHE, f"{code}.csv")
            if not os.path.exists(f):
                continue
            try:
                df = pd.read_csv(f, index_col=0, parse_dates=True)
                df.index = pd.to_datetime(df.index).tz_localize(None)
                if len(df) >= 25:
                    stock_dfs[code] = df
            except Exception:
                pass
        print(f">> オフライン価格キャッシュ使用: {len(stock_dfs)} 銘柄")
        return stock_dfs

    os.makedirs(PRICE_CACHE, exist_ok=True)
    today = get_target_date_str()
    stamp = os.path.join(PRICE_CACHE, "_updated.txt")
    last_update = ""
    if os.path.exists(stamp):
        try:
            with open(stamp, "r", encoding="utf-8") as f:
                last_update = f.read().strip()
        except Exception:
            pass

    stock_dfs = {}
    for code in codes:
        f = os.path.join(PRICE_CACHE, f"{code}.csv")
        if os.path.exists(f):
            try:
                df = pd.read_csv(f, index_col=0, parse_dates=True)
                df.index = pd.to_datetime(df.index).tz_localize(None)
                if len(df) >= 25:
                    stock_dfs[code] = df
            except Exception:
                pass

    min_expected = max(10, int(len(codes) * 0.5))
    # 過去キャッシュが短いと SMA200（200営業日）が計算できないため、十分な履歴が無ければ再取得する
    has_long_history = any(len(df) >= 200 for df in stock_dfs.values())
    start_date = (_jst_now() - timedelta(days=PRICE_DAYS)).strftime("%Y-%m-%d")
    if last_update != today or len(stock_dfs) < min_expected or not has_long_history:
        print(f">> 価格キャッシュを更新します（前回更新: {last_update or 'なし'} / 既存 {len(stock_dfs)} 銘柄）")
        downloaded = download_ohlcv_batch(codes, stock_dfs, start_date)
        if downloaded > 0:
            with open(stamp, "w", encoding="utf-8") as f:
                f.write(today)
            print(f">> 価格キャッシュ更新完了: {downloaded} 銘柄取得")
        else:
            print(">> ⚠️ 日足ダウンロードが0件のため、更新スタンプは書き込みません（次回再取得されます）")
    else:
        print(f">> 本日分の価格キャッシュを使用します（{len(stock_dfs)} 銘柄）")

    return stock_dfs


# ---------------------------------------------------------------- ファンダメンタル
def load_cached_fundamentals():
    if not os.path.exists(DB_PATH):
        return {}
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("SELECT code, per, pbr, roe, op_margin, div_yield, graham_price FROM daily_stocks")
        rows = c.fetchall()
        cache = {}
        for r in rows:
            cache[r[0]] = {
                "per": r[1], "pbr": r[2], "roe": r[3], "op_margin": r[4],
                "div_yield": r[5], "graham_price": r[6],
            }
        conn.close()
        return cache
    except Exception:
        conn.close()
        return {}


def fetch_single_fundamental(code):
    try:
        ticker = yf.Ticker(f"{code}.T")
        info = ticker.info
        if not info:
            return code, None
        return code, info
    except Exception:
        return code, None


def _as_float(v):
    """yfinance はごく稀に文字列（"N/A" 等）を返すため、安全に float へ変換する。"""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).replace(",", "").replace("%", "").strip()
        return float(s)
    except (TypeError, ValueError):
        return None


def _earnings_from_info(info):
    """yfinance info から次回決算日（推定）を JST 日付で返す。追加通信なしで使える。"""
    ts = None
    if info:
        ts = info.get("earningsTimestampStart") or info.get("earningsTimestampEnd")
    if not ts:
        return None
    try:
        return (datetime.utcfromtimestamp(float(ts)) + timedelta(hours=9)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        return None


def _fundamentals_from_info(info, current_price):
    eps = _as_float(info.get("trailingEps"))
    bps = _as_float(info.get("bookValue"))
    pe = _as_float(info.get("trailingPE")) or _as_float(info.get("forwardPE"))
    pb = _as_float(info.get("priceToBook"))
    roe = _as_float(info.get("returnOnEquity"))
    op_margin = _as_float(info.get("operatingMargins"))
    div_yield = _as_float(info.get("dividendYield"))
    div_rate = _as_float(info.get("dividendRate"))

    if (pe is None or pe <= 0) and (eps is not None and eps > 0):
        pe = current_price / eps
    if (pb is None or pb <= 0) and (bps is not None and bps > 0):
        pb = current_price / bps
    if (eps is None or eps <= 0) and (pe is not None and pe > 0):
        eps = current_price / pe
    if (bps is None or bps <= 0) and (pb is not None and pb > 0):
        bps = current_price / pb

    roe_pct = (roe * 100) if (roe is not None and roe < 1.0) else (roe if roe else 0.0)
    op_margin_pct = (op_margin * 100) if (op_margin is not None and op_margin < 1.0) else (op_margin if op_margin else 0.0)
    if div_yield is not None:
        div_yield_pct = (div_yield * 100) if div_yield < 0.20 else (div_yield if div_yield <= 20.0 else 0.0)
    elif div_rate is not None and div_rate > 0 and current_price > 0:
        div_yield_pct = min(20.0, (div_rate / current_price) * 100)
    else:
        div_yield_pct = 0.0

    return eps, bps, pe, pb, roe_pct, op_margin_pct, div_yield_pct


# ---------------------------------------------------------------- 統合スキャン
def scan_market_merged(stock_list, params):
    codes = [s["コード"] for s in stock_list]
    stock_map = {s["コード"]: s for s in stock_list}
    ohlcv = fetch_ohlcv_all(codes)
    cached_fund = load_cached_fundamentals()

    latest_fund = {}
    if OFFLINE:
        print(">> オフライン: ファンダ最新取得をスキップ（data/stocks.db のキャッシュを使用）")
    else:
        print(f">> 最新ファンダメンタルズ情報を取得中...（{len(ohlcv)} 銘柄）")
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(fetch_single_fundamental, c): c for c in ohlcv.keys()}
            for future in as_completed(futures):
                code = futures[future]
                try:
                    _, info = future.result()
                    if info:
                        latest_fund[code] = info
                except Exception:
                    pass

    results = []
    errors = []
    for code, df in ohlcv.items():
        try:
            s_info = stock_map.get(code)
            if not s_info:
                continue
            name = s_info["銘柄名"]
            sector = s_info.get("33業種区分", "その他")
            market = market_label(s_info)

            feat = F.compute_daily_features(df)
            weekly = F.compute_weekly_features(df)
            price = float(feat["close"][-1])
            if price <= 0:
                continue

            val_ratio = round(float(feat["val_ratio_5d"][-1]), 2)
            tier = F.tier_for_price(price, params["price_tiers"])
            ctx = F.compute_stock_context(df, feat, weekly)
            warnings = F.evaluate_warnings(price, val_ratio, params, ctx)
            score = F.compute_technical_score(feat, params, weekly["trend_up"])
            try:
                pattern_summary = PAT.latest_pattern_summary(feat)
            except Exception:
                pattern_summary = ""

            w_down = bool(
                len(weekly["close"]) >= 13
                and not np.isnan(weekly["sma13"][-1])
                and weekly["close"][-1] < weekly["sma13"][-1]
            )

            gc_raw = int(feat["gc_days"][-1])
            gc_days = gc_raw if gc_raw < 900 else None

            info = latest_fund.get(code)
            eps = bps = pe = pb = None
            roe_pct = op_margin_pct = div_yield_pct = 0.0
            if info:
                eps, bps, pe, pb, roe_pct, op_margin_pct, div_yield_pct = _fundamentals_from_info(info, price)
            earnings_date = _earnings_from_info(info) if info else None

            if not (eps and bps and eps > 0 and bps > 0) and (code in cached_fund):
                c_item = cached_fund[code]
                if c_item.get("per") and c_item.get("pbr"):
                    pe = c_item["per"]
                    pb = c_item["pbr"]
                    eps = price / pe if pe > 0 else 0
                    bps = price / pb if pb > 0 else 0
                    roe_pct = c_item.get("roe", 0.0)
                    op_margin_pct = c_item.get("op_margin", 0.0)
                    div_yield_pct = c_item.get("div_yield", 0.0)

            if not (eps and bps and pe and pb and eps > 0 and bps > 0):
                continue

            mix_index = round(pe * pb, 2)
            graham_price = int(round(math.sqrt(22.5 * eps * bps)))
            discount_rate = round(((graham_price - price) / graham_price) * 100, 1)
            is_mini = (market == "プライム") or (300 <= price <= 50000)

            sma5 = int(round(float(feat["sma5"][-1]))) if not np.isnan(feat["sma5"][-1]) else None
            sma25 = int(round(float(feat["sma25"][-1]))) if not np.isnan(feat["sma25"][-1]) else None
            atr14 = round(float(feat["atr14"][-1]), 1) if not np.isnan(feat["atr14"][-1]) else None
            low_5d = int(round(float(np.min(feat["low"][-5:]))))
            high_20d = int(round(float(np.max(feat["high"][-20:]))))

            results.append({
                "code": code,
                "name": name,
                "market": market,
                "sector": sector,
                "is_mini": is_mini,
                "price": int(round(price)),
                "graham_price": graham_price,
                "discount_rate": discount_rate,
                "mix_index": mix_index,
                "per": round(pe, 1),
                "pbr": round(pb, 2),
                "roe": round(roe_pct, 1),
                "op_margin": round(op_margin_pct, 1),
                "div_yield": round(div_yield_pct, 2),
                "gc_days": gc_days,
                "avg_val_5d": int(round(float(feat["avg_val_5d"][-1]))),
                "val_ratio_5d": val_ratio,
                "sma5": sma5,
                "sma25": sma25,
                "low_5d": low_5d,
                "high_20d": high_20d,
                "score": score,
                "tier": tier["name"] if tier else "",
                "weekly_trend_up": bool(weekly["trend_up"]),
                "atr14": atr14,
                "warnings": [w["id"] for w in warnings],
                "earnings_date": earnings_date,
                "ctx": ctx,
                "pattern_summary": pattern_summary,
                "excluded": w_down,
            })
        except Exception as e:
            errors.append((code, type(e).__name__, str(e)))
            continue

    if errors:
        print(f">> ⚠️ スキャンで {len(errors)} 銘柄がエラー（先頭5件を表示）:")
        for code, err_type, err_msg in errors[:5]:
            print(f"   - {code}: {err_type}: {err_msg}")
    print(f">> 統合スキャン有効銘柄: {len(results)} 件")
    return results


def build_pool(results, params):
    ai = params.get("ai", {})
    pool_max = ai.get("stage1_pool_max", 40)
    eligible = [r for r in results if not r["excluded"]]
    pool = sorted(eligible, key=lambda r: -r["score"])[:pool_max]
    return pool


def build_price_range_pool(results, params):
    """価格レンジ内（price_filter）だけの候補プール＝第2母集団を作る。

    全体プール（build_pool）とは別に、レンジ内をスコア順に並べたプールを返す。
    レンジ内を専用の母集団としてAIに順位付けさせることで「その中での確実性順」を得る。
    price_filter が無効、またはレンジ内が空なら [] を返す。
    """
    pf = params.get("price_filter") or {}
    if not pf.get("enabled"):
        return []
    pool_max = params.get("ai", {}).get("stage1_pool_max", 40)
    eligible = [r for r in results if not r["excluded"] and not F.is_price_excluded(r["price"], params)]
    return sorted(eligible, key=lambda r: -r["score"])[:pool_max]


# ---------------------------------------------------------------- ニュース（プール分のみ）
_SEARCH_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# まとめ・転載・UGC（アグリゲータ）とみなす出典（source名/ドメインの部分一致）。strategy_params で上書き可。
_DEFAULT_NEWS_BLOCK_SOURCES = [
    "note.com", "note", "minkabu.jp", "みんかぶ", "moomoo", "unisba",
]
# 見出しに含まれていたらノイズとみなす語（まとめ・ランキング・掲示板系）。strategy_params で上書き可。
_DEFAULT_NEWS_BLOCK_KEYWORDS = [
    "まとめ", "ランキング", "注目銘柄", "銘柄まとめ", "なのか", "掲示板", "知恵袋", "噂",
]


def _news_cfg(params):
    """ノイズ除去の設定（除外する出典・見出しキーワード）を返す。"""
    ai = (params or {}).get("ai", {})
    block_sources = ai.get("news_block_sources")
    if not isinstance(block_sources, list):
        block_sources = _DEFAULT_NEWS_BLOCK_SOURCES
    block_words = ai.get("news_block_keywords")
    if not isinstance(block_words, list):
        block_words = _DEFAULT_NEWS_BLOCK_KEYWORDS
    return ([str(x).lower() for x in block_sources if x],
            [str(x) for x in block_words if x])


def _to_jst_date(dt):
    """datetime を JST の YYYY-MM-DD 文字列にする（None は None）。"""
    if dt is None:
        return None
    try:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")
    except Exception:
        return None


def _domain_of(url):
    try:
        host = urllib.parse.urlparse(url or "").netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def _norm_headline(title):
    """重複判定用に空白を除いた見出しキー。"""
    return re.sub(r"\s+", "", str(title or ""))


def _strip_source_suffix(title, source):
    """Google News 見出し末尾の『 - 媒体名』を落とす（あれば）。"""
    t = str(title or "").strip()
    if source:
        suffix = " - " + str(source).strip()
        if t.endswith(suffix):
            t = t[: -len(suffix)].strip()
    return t


def _is_noise_news(item, block_sources, block_words):
    """まとめ/転載/UGC（アグリゲータ）由来の見出しかどうかを判定する。"""
    title = str(item.get("title") or "")
    hay = (str(item.get("source") or "") + " " + str(item.get("domain") or "")).lower()
    for b in block_sources:
        if b and b in hay:
            return True
    for w in block_words:
        if w and w in title:
            return True
    return False


def _news_line(item):
    """AIプロンプト用の1行表記: 『YYYY-MM-DD 出典: 見出し』（文字列はそのまま）。"""
    if isinstance(item, str):
        return item
    date = item.get("date") or "日付不明"
    src = item.get("source") or item.get("domain") or "出典不明"
    return f"{date} {src}: {item.get('title') or ''}".strip()


def _fetch_gnews_rss(name, days, max_items):
    """Google News RSS から直近 days 日の見出しを新しい順に返す。

    返り値: [{title, source, domain, date, url}] のリスト（出典・日付つき）。
    """
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(name)
           + "&hl=ja&gl=JP&ceid=JP:ja")
    try:
        res = requests.get(url, headers={"User-Agent": _SEARCH_UA}, timeout=20)
        if res.status_code != 200 or not res.content.lstrip().startswith(b"<?xml"):
            return []
        root = ET.fromstring(res.content)
    except Exception:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    rows = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if not title:
            continue
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        sdomain = _domain_of(src_el.get("url") if src_el is not None else "")
        try:
            pdt = parsedate_to_datetime((it.findtext("pubDate") or "").strip())
            if pdt is not None and pdt.tzinfo is None:
                pdt = pdt.replace(tzinfo=timezone.utc)
        except Exception:
            pdt = None
        if pdt is not None and pdt < cutoff:
            continue
        rows.append((pdt, {
            "title": _strip_source_suffix(title, source),
            "source": source,
            "domain": sdomain,
            "date": _to_jst_date(pdt),
            "url": (it.findtext("link") or "").strip(),
        }))
    rows.sort(key=lambda x: (x[0] is None, x[0] if x[0] is not None else datetime.min.replace(tzinfo=timezone.utc)),
              reverse=True)
    out, seen = [], set()
    for _pdt, item in rows:
        key = _norm_headline(item["title"])
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _fetch_yf_news(code, max_items):
    """yfinance .news の見出し（フォールバック/併用）。新旧の構造差を吸収。"""
    try:
        items = yf.Ticker(f"{code}.T").news or []
    except Exception:
        return []
    out = []
    for n in items:
        content = n.get("content") if isinstance(n.get("content"), dict) else None
        if content:
            title = content.get("title")
            provider = (content.get("provider") or {}).get("displayName") if isinstance(content.get("provider"), dict) else None
            url = None
            for k in ("canonicalUrl", "clickThroughUrl"):
                if isinstance(content.get(k), dict) and content[k].get("url"):
                    url = content[k]["url"]
                    break
            pdate = content.get("pubDate") or content.get("displayTime")
            try:
                pdt = datetime.fromisoformat(str(pdate).replace("Z", "+00:00")) if pdate else None
            except Exception:
                pdt = None
        else:
            title = n.get("title")
            provider = n.get("publisher")
            url = n.get("link")
            ts = n.get("providerPublishTime")
            try:
                pdt = datetime.fromtimestamp(float(ts), tz=timezone.utc) if ts else None
            except Exception:
                pdt = None
        if not title:
            continue
        out.append({
            "title": str(title).strip(),
            "source": str(provider).strip() if provider else "",
            "domain": _domain_of(url),
            "date": _to_jst_date(pdt),
            "url": url or "",
        })
        if len(out) >= max_items:
            break
    return out


def fetch_news_for_pool(pool, params=None):
    """候補銘柄のニュース見出しを取得する。

    情報源は strategy_params の ai.news_source で切替:
      - "gnews"    : Google News RSS（既定。失敗時は yfinance にフォールバック）
      - "yfinance" : 従来の yfinance .news
      - "hybrid"   : Google News RSS を優先し、yfinance を重複除外して併用
    まとめ/転載/UGC（アグリゲータ）は除外し、各見出しに「出典・日付・URL」を付ける。
    """
    ai = (params or {}).get("ai", {})
    source = ai.get("news_source", "gnews")
    days = int(ai.get("news_days", 14))
    max_items = int(ai.get("news_max", 5))
    block_sources, block_words = _news_cfg(params)
    news_map = {}
    total = len(pool)
    for i, r in enumerate(pool):
        code = r["code"]
        name = r.get("name") or ""
        items = []
        if source in ("gnews", "hybrid") and name:
            items = _fetch_gnews_rss(name, days, max_items * 2)
        use_yf = source == "yfinance" or (source in ("gnews", "hybrid") and not items)
        if use_yf:
            yf_items = _fetch_yf_news(code, max_items * 2)
            items = yf_items or items
        elif source == "hybrid":
            seen = {_norm_headline(x["title"]) for x in items}
            for h in _fetch_yf_news(code, max_items * 2):
                k = _norm_headline(h["title"])
                if k not in seen:
                    items.append(h)
                    seen.add(k)
        # ノイズ（アグリゲータ/まとめ）除去 → 重複除去 → 上限
        cleaned, seen = [], set()
        for h in items:
            if _is_noise_news(h, block_sources, block_words):
                continue
            k = _norm_headline(h["title"])
            if not k or k in seen:
                continue
            seen.add(k)
            cleaned.append(h)
            if len(cleaned) >= max_items:
                break
        if cleaned:
            news_map[code] = cleaned
        if i < total - 1:
            time.sleep(0.2)
    return news_map


# ---------------------------------------------------------------- Stage2 (Gemini / DeepSeek)
def sector_color_map(results, params):
    """業種ごとの色（25日線の上比率）。全銘柄（excluded含む）で数える。

    緑 >= green_min_pct / 黄 >= yellow_min_pct / 赤 それ未満。
    「上昇中の銘柄だけ」を集めると上振れするので、除外はしない。
    """
    cfg = (params or {}).get("sector_color") or {}
    green_min = float(cfg.get("green_min_pct", 50))
    yellow_min = float(cfg.get("yellow_min_pct", 30))
    groups = {}
    for r in results or []:
        if float(r.get("price") or 0) <= 0:
            continue
        sec = str(r.get("sector") or "")
        if not sec:
            continue
        groups.setdefault(sec, []).append(r)
    out = {}
    for sec, rows in groups.items():
        n = len(rows)
        above = sum(1 for r in rows if float((r.get("ctx") or {}).get("dist_sma25_pct") or 0) > 0)
        pct = round(above / n * 100, 1) if n else None
        if pct is None:
            color = "unknown"
        elif pct >= green_min:
            color = "green"
        elif pct >= yellow_min:
            color = "yellow"
        else:
            color = "red"
        out[sec] = {
            "n": n,
            "above_sma25_pct": pct,
            "color": color,
            "low_sample": n < 10,
        }
    return out


SECTOR_COLOR_LABELS = {"green": "緑", "yellow": "黄", "red": "赤", "unknown": "不明"}


def _sector_color_text(info):
    if not info:
        return "不明"
    return "%s(25日線上%s%%・%d銘柄)" % (
        SECTOR_COLOR_LABELS.get(info.get("color"), "不明"),
        info.get("above_sma25_pct"),
        info.get("n") or 0,
    )


def apply_sector_filter(ai_map, sector_colors, params):
    """赤業種の「推奨」を「様子見」に格下げする（AIの判断に任せない）。"""
    cfg = (params or {}).get("sector_color") or {}
    if not cfg.get("enabled", True) or not isinstance(ai_map, dict) or not sector_colors:
        return ai_map
    if not cfg.get("block_red_in_recommend", True):
        return ai_map
    blocked = 0
    for s in ai_map.get("stocks") or []:
        sec = str(s.get("sector") or "")
        info = sector_colors.get(sec) or {}
        s["sector_color"] = info.get("color")
        s["sector_above_sma25_pct"] = info.get("above_sma25_pct")
        s["sector_n"] = info.get("n")
        if str(s.get("verdict")) != "recommend":
            continue
        if info.get("color") == "red":
            note = "業種が赤（25日線上%s%%・%d銘柄）のため推奨から外す" % (
                info.get("above_sma25_pct"),
                info.get("n") or 0,
            )
        elif info.get("low_sample"):
            note = "業種の銘柄数が少ない（%d銘柄・参考外）ため推奨から外す" % (info.get("n") or 0)
        else:
            continue
        s["verdict"] = "watch"
        s["sector_blocked"] = True
        reason = str(s.get("reason") or "").strip()
        s["reason"] = (reason + " / " + note) if reason else note
        blocked += 1
    if blocked:
        print(f">> セクター色: 赤業種のため推奨から格下げ {blocked} 件")
    return ai_map


def _build_ai_prompt(pool, fund_map, news_map=None, params=None, base_date=None, sector_colors=None):
    news_map = news_map or {}
    sector_colors = sector_colors or {}
    warn_desc = {w.get("id"): w.get("description") for w in (params or {}).get("warnings", [])}
    base_date = base_date or _jst_now().strftime("%Y-%m-%d")
    lines = []
    for r in pool:
        ctx = r.get("ctx") or {}
        plan = F.compute_entry_plan(ctx, params)
        fund = fund_map.get(r["code"]) or {}
        parts = [
            f"{r['code']} {r['name']}",
            f"市場:{r['market']} 業種:{r['sector']}",
            f"業種の色:{_sector_color_text(sector_colors.get(str(r.get('sector') or '')))}",
            f"株価:{ctx.get('price', r['price'])}円 スコア:{r['score']} 価格帯:{r.get('tier') or '-'}",
            f"グレアム理論株価:{r.get('graham_price')}円 割安度:{r.get('discount_rate')}%",
            f"GC:{r['gc_days'] if r['gc_days'] is not None else 'なし'}日前",
            f"5日平均代金:{r['avg_val_5d']}千円 増加率:{r['val_ratio_5d']}倍",
            f"ATR14:{r['atr14']}円(ATR比:{ctx.get('atr_pct')}%)",
            f"支持20日:{ctx.get('support_20d')} 抵抗20日:{ctx.get('resistance_20d')}",
            f"上髭ATR比:{ctx.get('upper_shadow_atr')} 下髭:{ctx.get('lower_shadow_atr')} レンジ位置:{ctx.get('range_position')}",
            f"週足↑:{ctx.get('weekly_trend_up')} 月足↑:{ctx.get('monthly_trend_up')}",
            f"5日:{ctx.get('ret_5d_pct')}% 20日:{ctx.get('ret_20d_pct')}%",
            f"SMA5/25/200:{ctx.get('sma5')}/{ctx.get('sma25')}/{ctx.get('sma200')}",
            f"25日乖離:{ctx.get('dist_sma25_pct')}% 5日乖離:{ctx.get('dist_sma5_pct')}%",
            f"RSI14:{ctx.get('rsi14')} 連騰:{ctx.get('run_up_days')}日 寄付ギャップ:{ctx.get('gap_pct')}%",
            f"過熱度:{plan['overheat_level']} ルール推奨入口:{plan['suggested_entry_type']} 押し目候補:{plan['entry_zone_low']}〜{plan['entry_zone_high']}円",
        ]
        if r.get("pattern_summary"):
            parts.append(f"型:{r['pattern_summary']}")
        if fund:
            parts.append(
                f"PER:{fund.get('per')}倍 PBR:{fund.get('pbr')}倍 ROE:{fund.get('roe')}% "
                f"営利:{fund.get('op_margin')}% 配当:{fund.get('div_yield')}%"
            )
        warn_ids = r.get("warnings") or []
        if warn_ids:
            labels = [str(warn_desc.get(w) or w) for w in warn_ids]
            parts.append("過熱警戒:" + " / ".join(labels))
        ed = r.get("earnings_date")
        if ed:
            d = _days_until(ed, base_date)
            if d is not None and 0 <= d <= EARNINGS_HORIZON_DAYS:
                parts.append(f"決算:{ed}(あと{d}日・接近)")
            else:
                parts.append(f"決算:{ed}")
        headlines = news_map.get(r["code"]) or []
        if headlines:
            parts.append("ニュース:" + " / ".join(_news_line(h) for h in headlines[:3]))
        lines.append(" | ".join(str(x) for x in parts))
    return "\n".join(lines)


def _ai_system_prompt(max_picks=5, max_output=15):
    return (
        PERSONA_JA + "\n"
        "あなたは日本株スイングトレードのプロ。以下の候補銘柄を、上昇期待・リスク・流動性・テクニカル・"
        "ファンダメンタルの観点で1位から順位づけしてください。"
        f"verdict=recommend は本当に買い推奨できる銘柄だけに付け、件数を無理に埋めないでください（該当が無ければ0件で構いません。上限{max_picks}件）。"
        "【最重要】イナゴ買いによる高値掴みの防止を最優先してください。"
        "短期急騰・移動平均からの大きな乖離・RSI高値・窓開け・上ヒゲ拒否などの過熱サイン（過熱度 moderate / strong / extreme）がある銘柄では、"
        "現在値での成行追いかけ（breakout_chase）を推奨せず、押し目（pullback_wait）や打診（probe_only）に切り替えるか、"
        "見送り（wait）にしてください。"
        "一方、ウォークフォワード検証（OOS）では『過熱度 low』かつルール推奨入口が breakout_chase の銘柄は成行/浅い押し目の方が深い指値待ちより期待値が高く、"
        "過度に深い pullback_wait にすると約定せず取り逃がし（機会損失）になります。過熱度 low でトレンドとカタリストが揃う銘柄は、"
        "反射的に深い pullback_wait にせず breakout_chase または5日線近辺の浅いエントリーを優先してください。"
        "【過去検証メモ（参考）】日本株の短期〜スイング検証では、GC(20,60)直後・ダブルボトム・フラッグ/ペナントは平均リターンが市場平均を下回る傾向、"
        "DC(5,25)/DC(20,60)直後や押し目は相対的に良好でした。ただし平均的な傾向であり、型だけに依存せず、トレンド・過熱回避・決算を優先してください。"
        "entry_type は次から1つだけ選んでください: "
        "breakout_chase（上昇余地あり・追いかけ可）/ pullback_wait（移動平均・サポート近辺の押し目待ち）/ "
        "probe_only（過熱強・小口の打診のみ）/ wait（見送り・様子見）。"
        "breakout_chase / pullback_wait / probe_only は verdict=recommend を使ってよく、wait は watch / caution にしてください。"
        "entry_price は entry_type に応じた具体値（追いかけ=現値〜直近高値、押し目待ち=5日線や直近サポート近辺）を必ず数値で示し、"
        "pullback_wait では「何円まで待つか」を明記してください。"
        "回答は必ず以下のJSONのみを返してください（Markdownやコードフェンスなし）:"
        '{"overall":"市場・テーマの総評（2〜3文）",'
        '"stocks":[{"code":"候補一覧に記載の実際の銘柄コード文字列","rank":1,"verdict":"recommend",'
        '"entry_type":"breakout_chase",'
        '"reason":"おすすめ理由","news_note":"その銘柄の直近の材料・ニュース（与えたニュース見出しや一般知識から判断。不明なら要確認）",'
        '"entry_strategy":"押し目狙い","entry_price":数値,"support":数値,"resistance":数値,'
        '"tp_price":数値,"sl_price":数値,"trailing_plan":"トレーリング計画の説明"}]}'
        "verdict は recommend（推奨）/ watch（様子見）/ neutral（中立）/ caution（注意）/ avoid（回避）のいずれか1つだけを使ってください。"
        "code は必ず候補一覧に記載された実際のコードをそのままコピーし、「...」や省略形は使わないでください。"
        "news_note は直近の決算・ニュース・材料を具体的に記述し、見出しや確度が無い銘柄は『要確認』と付記してください。"
        "ニュースは『日付 出典: 見出し』の形式で与えられます。日付が古い情報や出所が不明な情報は材料として扱わず、"
        "怪しい場合は『要確認』としてください。"
        "JSONが長すぎると途中で切れて無効になるため、reason / news_note / entry_strategy / trailing_plan は各60文字以内で簡潔にまとめてください。"
        f"stocks 配列には、あなたが選んだ上位{max_output}銘柄程度と、verdict=recommend を付けた全銘柄のみを含めてください（全候補を返す必要はありません。迷ったら上位を優先）。"
        "画像は使用しない。数値は与えられたデータに基づく。最終判断は人間が行う前提。"
    )


def _call_deepseek(user, system, params):
    key = os.environ.get("DEEPSEEK_API_KEY")
    ai = params.get("ai", {})
    if not key:
        print(">> DEEPSEEK_API_KEY 未設定のためAIをスキップします")
        return None
    url = "https://api.deepseek.com/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": ai.get("model", "deepseek-flash"),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    last_err = None
    for attempt in range(3):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=180)
            if resp.status_code in (429, 500, 502, 503, 504):
                last_err = f"{resp.status_code} {resp.reason}: {resp.text[:200]}"
                time.sleep(min(2 ** attempt, 10))
                continue
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = _extract_json(content)
            if parsed is None:
                last_err = "JSON解析失敗"
                print(f">> DeepSeek 200 OKだがJSON解析失敗（応答先頭）: {content[:300]}")
                time.sleep(min(2 ** attempt, 10))
                continue
            return parsed
        except Exception as e:
            last_err = str(e)
            time.sleep(min(2 ** attempt, 10))
    print(f">> DeepSeek呼び出し失敗（技術スコアでフォールバック）: {last_err}")
    return None


def _call_gemini(user, system, params):
    key = os.environ.get("GEMINI_API_KEY")
    ai = params.get("ai", {})
    if not key:
        return None
    models = [ai.get("model", "gemini-3.6-flash")]
    for m in ("gemini-3.1-pro-preview",):
        if m not in models:
            models.append(m)
    last_err = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        for attempt in range(5):
            try:
                resp = requests.post(url, params={"key": key}, json=payload, timeout=120)
                if resp.status_code in (500, 502, 503, 504):
                    last_err = f"{resp.status_code} {resp.reason} ({model}): {resp.text[:200]}"
                    time.sleep(min(2 ** attempt, 20))
                    continue
                if resp.status_code == 429:
                    last_err = f"{resp.status_code} {resp.reason} ({model}): {resp.text[:200]}"
                    if "quota" in resp.text.lower():
                        print(f">> Gemini {model} は課金クォータ超過のためスキップします")
                        break
                    time.sleep(min(2 ** attempt, 20))
                    continue
                resp.raise_for_status()
                data = resp.json()
                cand = (data.get("candidates") or [{}])[0]
                finish = cand.get("finishReason")
                parts = (cand.get("content") or {}).get("parts") or [{}]
                text = parts[0].get("text", "") or ""
                parsed = _extract_json(text)
                if parsed is None:
                    last_err = f"{model} JSON解析失敗 (finishReason={finish}, len={len(text)})"
                    print(f">> Gemini {model} は200 OKだがJSON解析失敗 "
                          f"(finishReason={finish}, 応答長={len(text)})（応答先頭）: {text[:300]}")
                    time.sleep(min(2 ** attempt, 10))
                    continue
                return parsed
            except requests.exceptions.HTTPError as e:
                last_err = f"{e} ({model}): {e.response.text[:200] if e.response is not None else ''}"
                break
            except Exception as e:
                last_err = f"{e} ({model})"
                break
        print(f">> Gemini {model} 失敗: {last_err} → 次のモデルへフォールバック")
    print(f">> Gemini呼び出し失敗（技術スコアでフォールバック）: {last_err}")
    return None


def _call_gemini_grounding(user_prompt, system_prompt, params):
    """Gemini API + Google Search Grounding（リアルタイムWeb検索）で候補の決算日・IR・悪材料を調査する。

    仕様上の注意:
      - Gemini の Google Search ツール有効時は responseMimeType='application/json' と同時指定すると
        モデルによって 400 InvalidArgument となるため、Step 1 は検索付きテキスト応答として取得する。
      - Step 1 のテキストから直接 JSON が抽出できれば1回の通信で完了し、抽出できない場合のみ
        Step 2（検索なし・JSON強制）で構造化する二段構成とする。
    """
    key = os.environ.get("GEMINI_API_KEY")
    if not key or OFFLINE:
        return None
    ai = (params or {}).get("ai") or {}
    primary = ai.get("grounding_model") or "gemini-3-flash-preview"
    models = [primary]
    for m in ("gemini-3-flash-preview", "gemini-3.1-pro-preview"):
        if m not in models:
            models.append(m)

    last_err = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {
                "temperature": 0.1,
                "thinkingConfig": {"thinkingLevel": "low"},
            },
        }
        for attempt in range(3):
            try:
                resp = requests.post(url, params={"key": key}, json=payload, timeout=120)
                if resp.status_code in (500, 502, 503, 504):
                    last_err = f"{resp.status_code} {resp.reason} ({model})"
                    time.sleep(min(2 ** attempt, 10))
                    continue
                if resp.status_code == 429:
                    last_err = f"429 quota/rate limit ({model})"
                    print(f">> Gemini Grounding ({model}) クォータ/レート制限のためスキップします")
                    break
                if resp.status_code == 400:
                    last_err = f"400 {resp.text[:180]} ({model})"
                    break
                resp.raise_for_status()
                data = resp.json()
                cand = (data.get("candidates") or [{}])[0]
                parts = (cand.get("content") or {}).get("parts") or []
                text = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text"))
                gmeta = cand.get("groundingMetadata") or {}
                queries = gmeta.get("webSearchQueries") or []
                sources = []
                for ch in gmeta.get("groundingChunks") or []:
                    web = (ch or {}).get("web") or {}
                    if web.get("uri") or web.get("title"):
                        sources.append({"title": web.get("title"), "uri": web.get("uri")})

                parsed = _extract_json(text)
                if parsed is None and text.strip():
                    # Step 2: 検索結果テキストを JSON へ構造化（検索ツールなし・responseMimeType指定）
                    fmt_payload = {
                        "systemInstruction": {
                            "parts": [{"text": "与えられた調査メモを、指定されたJSON形式（{\"stocks\":[...]}）のみに変換して返してください。"}]
                        },
                        "contents": [{"role": "user", "parts": [{"text": text}]}],
                        "generationConfig": {
                            "temperature": 0.0,
                            "responseMimeType": "application/json",
                            "thinkingConfig": {"thinkingLevel": "low"},
                        },
                    }
                    fmt_resp = requests.post(url, params={"key": key}, json=fmt_payload, timeout=60)
                    if fmt_resp.status_code == 200:
                        fmt_cand = (fmt_resp.json().get("candidates") or [{}])[0]
                        fmt_parts = (fmt_cand.get("content") or {}).get("parts") or [{}]
                        parsed = _extract_json(fmt_parts[0].get("text", "") or "")

                if isinstance(parsed, dict) and isinstance(parsed.get("stocks"), list):
                    return {
                        "model": model,
                        "queries": queries,
                        "sources": sources[:20],
                        "stocks": parsed["stocks"],
                    }
                last_err = f"{model} Grounding JSON抽出失敗 (len={len(text)})"
            except Exception as e:
                last_err = f"{e} ({model})"
                break
        print(f">> Gemini Grounding ({model}) 失敗: {last_err}")
    return None


def ground_candidates_with_gemini(candidates, base_date, params, force_ai=False):
    """上位候補（最大 grounding_max_stocks 件）の次回決算発表日・直近決算内容・悪材料をGoogle検索で裏取りする。

    返り値: {code: {next_earnings_date, last_earnings_note, bad_news, has_fatal_risk}} の辞書（失敗時は {}）。
    """
    ai = (params or {}).get("ai") or {}
    if not ai.get("grounding_enabled", True) or OFFLINE:
        return {}
    if not os.environ.get("GEMINI_API_KEY"):
        return {}
    if not candidates:
        return {}

    os.makedirs(AI_ANALYSIS_DIR, exist_ok=True)
    cache_file = os.path.join(AI_ANALYSIS_DIR, f"{base_date}_grounding.json")
    max_n = int(ai.get("grounding_max_stocks", 10) or 10)
    targets = []
    seen = set()
    for c in candidates:
        code = str(c.get("code") or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        ctx = c.get("ctx") or {}
        targets.append({
            "code": code,
            "name": c.get("name") or "",
            "sector": c.get("sector") or "",
            "price": c.get("price"),
            "earnings_date": c.get("earnings_date"),
            "dist_sma25_pct": ctx.get("dist_sma25_pct") if ctx.get("dist_sma25_pct") is not None else c.get("dist_sma25_pct"),
            "rsi14": ctx.get("rsi14") if ctx.get("rsi14") is not None else c.get("rsi14"),
            "ret_5d_pct": ctx.get("ret_5d_pct") if ctx.get("ret_5d_pct") is not None else c.get("ret_5d_pct"),
            "overheat_level": c.get("overheat_level") or (F.compute_entry_plan(ctx, params).get("overheat_level") if ctx else None),
        })
        if len(targets) >= max_n:
            break

    if not targets:
        return {}

    cached_by_code = {}
    if os.path.exists(cache_file) and not force_ai:
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_doc = json.load(f)
            for item in (cached_doc or {}).get("stocks") or []:
                if isinstance(item, dict) and item.get("code"):
                    cached_by_code[str(item["code"]).strip()] = item
            if all(
                t["code"] in cached_by_code and cached_by_code[t["code"]].get("committee_verdict")
                for t in targets
            ):
                print(f">> 当日のGemini Groundingキャッシュを再利用: {cache_file}（{len(cached_by_code)}銘柄）")
                return cached_by_code
        except Exception:
            pass

    lines = [
        f"基準日: {base_date}",
        "以下の日本株について、Google検索（TDnet適時開示・株探・Yahoo!ファイナンス・企業IR・主要経済ニュース）を使い、",
        "4人の専門家（材料精査官・需給判定官・悪魔の代弁者・投資委員長）で合議し、結果をJSONで返してください。",
        "",
        "【調査対象銘柄】",
    ]
    for t in targets:
        ed_txt = t["earnings_date"] or "未取得"
        lines.append(
            f"- {t['code']} {t['name']}（業種:{t['sector'] or '-'} / 株価:{t['price']}円 / "
            f"25日乖離:{t['dist_sma25_pct']}% / RSI14:{t['rsi14']} / 5日騰落:{t['ret_5d_pct']}% / "
            f"過熱度:{t['overheat_level'] or '-'} / 手元決算日:{ed_txt}）"
        )

    system_prompt = (
        "あなたは日本株スイング（保有1〜8週間）の投資委員会（4人の専門家）を統括する議長です。\n"
        "Google検索（TDnet適時開示・株探・Yahoo!ファイナンス・企業IR・主要経済ニュース）で各銘柄の最新事実を確認し、\n"
        "内部で必ず以下の4人の専門家による合議（反証プロセス）を行ってから、最終結果のみをJSONで出力してください。\n\n"
        "【投資委員会の4人】\n"
        "1. 材料・ファンダ精査官（攻め）:\n"
        "   直近1〜2か月の決算・上方修正・増配・自社株買い（規模）・大型受注・M&Aなどの中身を精査し、\n"
        "   週〜月単位で機関投資家の買いが続く『本物の株価材料』かを strong / moderate / weak / none で評価する。\n"
        "   見出しだけでなく数値（増益率・進捗率・取得比率など）や一過性か構造変化かを確認する。\n"
        "2. 需給・織り込み判定官（タイミング）:\n"
        "   材料発表日と現在の株価指標（過熱度・25日乖離・RSI・5日騰落率）を照合し、\n"
        "   early（初動・未織り込み）/ fair（適温・押し目圏）/ priced_in（すでに織り込み済み・出尽くし警戒）を判定する。\n"
        "   なお過去検証では、過熱度lowの初動は深い押し目待ちより浅い押し目/ブレイクが優位、moderate以上は押し目徹底が優位。\n"
        "3. 悪魔の代弁者・リスク審査官（拒否権）:\n"
        "   意図的に『買って大負けする理由』だけを探す。\n"
        "   (a) 次回決算発表が基準日から7暦日（約5営業日）以内、(b) 下方修正・減配・公募増資/ワラント等の希薄化・不祥事・行政処分、\n"
        "   (c) 特別利益だけの見かけ増益・材料出尽くしの大陰線、のいずれかが確認されたら veto=true とする。\n"
        "4. 投資委員長（最終採決）:\n"
        "   馴れ合いの多数決は禁止。以下の厳格基準で committee_verdict を1つ選ぶ。\n"
        "   - reject: ③が veto=true（決算接近・致命的悪材料・明確な罠）\n"
        "   - hold_watch: ③は問題ないが、②が priced_in（出尽くし警戒）、または①が weak/none で買い材料が薄い\n"
        "   - approve_strong: ③ veto=false かつ ① strong かつ ② early または fair\n"
        "   - approve: ③ veto=false かつ ① moderate 以上 かつ ② early または fair\n\n"
        "【絶対ルール】\n"
        "- 検索で確認できた事実と日付だけを根拠にし、見つからない情報を推測で創作しない（不明なら『確認できず』と書く）。\n"
        "- 出力は必ず以下のJSONのみ（Markdownコードブロックや前置き不要）。各コメントは日本語で50文字以内に圧縮する。\n"
        '{"stocks":[{"code":"4桁コード","next_earnings_date":"YYYY-MM-DDまたはnull",'
        '"catalyst_quality":"strong|moderate|weak|none","priced_in_risk":"early|fair|priced_in",'
        '"veto":false,"committee_verdict":"approve_strong|approve|hold_watch|reject",'
        '"bull_note":"①材料精査官: 株価につながる根拠(50文字以内)",'
        '"timing_note":"②需給判定官: 織り込み度と押し目/初動の見立て(50文字以内)",'
        '"bear_note":"③リスク審査官: 最大の反証・懸念点(50文字以内。無ければ『重大な悪材料未確認』)",'
        '"chair_summary":"④委員長: 合議の結論(50文字以内)",'
        '"bad_news":"致命的悪材料の要約(無ければnull)","has_fatal_risk":false}]}'
    )
    print(f">> Gemini Google Search Grounding（4人合議）で上位候補 {len(targets)} 銘柄の材料・需給・リスクを精査中...")
    res = _call_gemini_grounding("\n".join(lines), system_prompt, params)
    if not res or not res.get("stocks"):
        return cached_by_code

    date_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    valid_cat = {"strong", "moderate", "weak", "none"}
    valid_priced = {"early", "fair", "priced_in"}
    valid_cv = {"approve_strong", "approve", "hold_watch", "reject"}
    for item in res["stocks"]:
        if not isinstance(item, dict) or not item.get("code"):
            continue
        code = str(item["code"]).strip()
        ned = str(item.get("next_earnings_date") or "").strip()
        item["next_earnings_date"] = ned if date_re.match(ned) else None
        cat = str(item.get("catalyst_quality") or "none").strip().lower()
        item["catalyst_quality"] = cat if cat in valid_cat else "none"
        pr = str(item.get("priced_in_risk") or "fair").strip().lower()
        item["priced_in_risk"] = pr if pr in valid_priced else "fair"
        item["veto"] = bool(item.get("veto"))
        item["has_fatal_risk"] = bool(item.get("has_fatal_risk")) or item["veto"]
        cv = str(item.get("committee_verdict") or "").strip().lower()
        if cv not in valid_cv:
            if item["veto"]:
                cv = "reject"
            elif item["priced_in_risk"] == "priced_in" or item["catalyst_quality"] in ("weak", "none"):
                cv = "hold_watch"
            elif item["catalyst_quality"] == "strong":
                cv = "approve_strong"
            else:
                cv = "approve"
        item["committee_verdict"] = cv
        # 後方互換（last_earnings_note）を bull_note / chair_summary から補完
        if not item.get("last_earnings_note"):
            item["last_earnings_note"] = item.get("chair_summary") or item.get("bull_note") or ""
        cached_by_code[code] = item

    save_doc = {
        "date": base_date,
        "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
        "model": res.get("model"),
        "queries": res.get("queries") or [],
        "sources": res.get("sources") or [],
        "stocks": list(cached_by_code.values()),
    }
    try:
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(save_doc, f, ensure_ascii=False, indent=2)
        print(f">> Gemini Grounding 結果を保存: {cache_file}（{len(cached_by_code)}銘柄）")
    except Exception as e:
        print(f">> ⚠️ Gemini Grounding 保存失敗: {e}")
    return cached_by_code


def apply_grounding_filter(results, ai_map, range_ai_map, grounding_by_code, base_date, params):
    """Grounding（4人合議＋Web検索）の結果を銘柄データとAI判定へ反映する（バランス型）。

    1. yfinance で欠損していた次回決算日（next_earnings_date）を補完する。
    2. 4人合議の判定・メモ（committee_verdict / catalyst_quality / priced_in_risk / bull_note / bear_note 等）を付与。
    3. 基準日から earnings_block_days（既定7暦日）以内に決算がある、または veto=True / committee_verdict=='reject' /
       has_fatal_risk=True / priced_in_risk=='priced_in'（出尽くし警戒）の銘柄は機械的に 'watch' へ格下げする。
    4. 一方、veto なしで材料が weak/none（地味な中小型株で記事が少ないだけ）の場合は格下げせず注記して残す。
    """
    if not grounding_by_code:
        return
    ai_cfg = (params or {}).get("ai") or {}
    block_days = int(ai_cfg.get("earnings_block_days", 7) or 7)

    # 1. 全銘柄レコード（results）の決算日を補完
    for r in results or []:
        code = str(r.get("code") or "")
        g = grounding_by_code.get(code)
        if not g:
            continue
        ned = g.get("next_earnings_date")
        if ned:
            du = _days_until(ned, base_date)
            if du is not None and du >= 0:
                r["earnings_date"] = ned

    # 2. AIマップ（全体・レンジ）の判定と合議メモを更新
    downgraded = 0
    for amap in (ai_map, range_ai_map):
        if not isinstance(amap, dict):
            continue
        for s in amap.get("stocks") or []:
            code = str(s.get("code") or "")
            g = grounding_by_code.get(code)
            if not g:
                continue
            ned = g.get("next_earnings_date")
            cv = g.get("committee_verdict")
            cat_q = g.get("catalyst_quality")
            priced_in = g.get("priced_in_risk")
            bull = str(g.get("bull_note") or "").strip()
            timing = str(g.get("timing_note") or "").strip()
            bear = str(g.get("bear_note") or "").strip()
            chair = str(g.get("chair_summary") or g.get("last_earnings_note") or "").strip()
            bad = str(g.get("bad_news") or "").strip()
            if bad.lower() in ("none", "null", "なし", "特になし"):
                bad = ""

            if cv:
                s["committee_verdict"] = cv
            if cat_q:
                s["catalyst_quality"] = cat_q
            if priced_in:
                s["priced_in_risk"] = priced_in
            if any((bull, timing, bear, chair)):
                s["committee_notes"] = {
                    "bull": bull,
                    "timing": timing,
                    "bear": bear,
                    "chair": chair,
                }

            summary_txt = chair or bull
            if summary_txt and summary_txt.lower() not in ("none", "null", "不明"):
                tag = "[Web合議]" if cv else "[Web確認]"
                cur_note = str(s.get("news_note") or "").strip()
                if not cur_note or cur_note == "要確認":
                    s["news_note"] = f"{tag} {summary_txt}"
                elif summary_txt not in cur_note:
                    s["news_note"] = _truncate_text(f"{cur_note} / {tag} {summary_txt}", 95)

            if str(s.get("verdict")) != "recommend":
                continue

            if ned:
                du = _days_until(ned, base_date)
                if du is not None and 0 <= du <= block_days:
                    note = f"Web検索で決算発表接近（{ned}・あと{du}日）を確認したため様子見へ格下げ"
                    s["verdict"] = "watch"
                    s["earnings_blocked"] = True
                    reason = str(s.get("reason") or "").strip()
                    s["reason"] = (reason + " / " + note) if reason else note
                    downgraded += 1
                    continue

            if g.get("veto") or cv == "reject" or (g.get("has_fatal_risk") and bad):
                detail = bad or bear or "リスク審査官の拒否権発動"
                note = f"投資委員会で拒否（{detail}）のため様子見へ格下げ"
                s["verdict"] = "watch"
                s["risk_blocked"] = True
                reason = str(s.get("reason") or "").strip()
                s["reason"] = (reason + " / " + note) if reason else note
                downgraded += 1
                continue

            if priced_in == "priced_in":
                detail = timing or "材料出尽くし・織り込み済み警戒"
                note = f"需給判定官が出尽くし警戒（{detail}）のため様子見へ格下げ"
                s["verdict"] = "watch"
                s["priced_in_blocked"] = True
                reason = str(s.get("reason") or "").strip()
                s["reason"] = (reason + " / " + note) if reason else note
                downgraded += 1
                continue

            # バランス型: weak/none（記事が少ない地味な中小型株など）は格下げせず注記して残す
            if cat_q in ("weak", "none"):
                reason = str(s.get("reason") or "").strip()
                if "材料確認薄" not in reason:
                    s["reason"] = (reason + "（材料確認薄・テクニカル主導）") if reason else "材料確認薄・テクニカル主導"

    if downgraded:
        print(f">> Gemini Grounding（4人合議）: 決算接近・懸念・出尽くしにより推奨から格下げ {downgraded} 件")


def call_ai(pool, fund_map, news_map, params, base_date=None, sector_colors=None):
    ai = params.get("ai", {})
    max_picks = ai.get("max_picks", ai.get("weekly_top_picks", 5))
    max_output = int(ai.get("max_output_stocks", 15))
    system = _ai_system_prompt(max_picks, max_output)
    provider = ai.get("provider", "deepseek")
    cap = ai.get("max_calls_per_run", 40)
    retry_cap = min(ai.get("retry_candidates", 15), cap)
    caps = [cap] if retry_cap >= cap else [cap, retry_cap]
    for c in caps:
        user = _build_ai_prompt(pool[:c], fund_map, news_map, params, base_date, sector_colors)
        res = _call_gemini(user, system, params) if provider == "gemini" else _call_deepseek(user, system, params)
        if res:
            return res
        print(f">> AI応答が得られませんでした（候補数 {c}）→ 候補を絞って再試行します")
    return None


def analyze_pool_with_ai(pool, fund_map, news_map, params, date, force_ai=False, cache_suffix="", sector_colors=None):
    """1つの母集団（全体 or 価格レンジ）をAIで順位付けする。

    母集団ごとにキャッシュ・保存する（全体=`{date}.json`、レンジ=`{date}_range.json`）。
    母集団を分けることで「その中での確実性順」を素直に得られる。
    """
    if not pool:
        return None
    os.makedirs(AI_ANALYSIS_DIR, exist_ok=True)
    ai_file = os.path.join(AI_ANALYSIS_DIR, f"{date}{cache_suffix}.json")
    label = cache_suffix.lstrip("_") or "global"
    if os.path.exists(ai_file) and not force_ai:
        try:
            with open(ai_file, "r", encoding="utf-8") as f:
                cached = json.load(f)
            ai_map = sanitize_ai_map(cached, pool)
            if ai_map:
                ai_map = apply_sector_filter(ai_map, sector_colors, params)
                print(f">> 当日のAI分析キャッシュを再利用（{label}）: {ai_file}")
                return ai_map
            print(f">> 当日のAI分析キャッシュが無効のため再取得します（{label}）: {ai_file}")
        except Exception:
            pass

    ai_map = call_ai(pool, fund_map, news_map, params, date, sector_colors)
    ai_map = sanitize_ai_map(ai_map, pool)
    ai_map = apply_sector_filter(ai_map, sector_colors, params)
    if ai_map:
        with open(ai_file, "w", encoding="utf-8") as f:
            json.dump(ai_map, f, ensure_ascii=False)
        print(f">> 当日のAI分析結果を保存（{label}）: {ai_file}")
    else:
        print(f">> ⚠️ AI応答が無効のため技術スコアでフォールバックします（{label}）")
    return ai_map


def _extract_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass
    start = text.find("[")
    end = text.rfind("]")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass
    return None


def sanitize_ai_map(ai_map, pool):
    if not isinstance(ai_map, dict):
        return None
    pool_codes = {str(r["code"]) for r in pool}
    pool_by_code = {str(r["code"]): r for r in pool}
    stocks = ai_map.get("stocks") or []
    normalized = []
    for s in stocks:
        if not isinstance(s, dict):
            continue
        code = s.get("code")
        if code is None:
            continue
        code = str(code).strip()
        if code in pool_codes:
            s["code"] = code
            s["sector"] = (pool_by_code.get(code) or {}).get("sector")
            normalized.append(s)
    if not normalized:
        print(f">> AI応答のstocksが無効（返却={len(stocks)}件, 有効=0件）: {stocks[:2]}")
        return None
    overall = ai_map.get("overall")
    if not overall or str(overall).strip() in ("", "..."):
        overall = None
    return {"overall": overall, "stocks": normalized}


# ---------------------------------------------------------------- 出力
def _to_num(v):
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return int(round(f)) if float(f).is_integer() else round(f, 2)
    except (TypeError, ValueError):
        return v


def _ai_rank(item):
    try:
        return int(item.get("rank"))
    except (TypeError, ValueError):
        return None


def _fmt_yen(v):
    try:
        return f"¥{int(round(float(v))):,}"
    except (TypeError, ValueError):
        return "-"


def _truncate_text(text, limit):
    if not text:
        return ""
    text = str(text).replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


# AI判定の優先度（小さいほど上位）。未知のverdictやAIなしは9（最下位）。
VERDICT_PRIORITY = {
    "recommend": 0,   # 推奨（買い）
    "watch": 1,       # 様子見
    "neutral": 2,     # 中立
    "hold": 3,        # 保有継続
    "caution": 4,     # 注意
    "avoid": 5,       # 回避
    "sell": 5,
}

# Discord通知で使う判定ラベル
VERDICT_LABELS = {
    "recommend": "🎯推奨",
    "watch": "👀様子見",
    "neutral": "⚪中立",
    "hold": "📌保有継続",
    "caution": "⚠️注意",
    "avoid": "⚠️回避",
    "sell": "⚠️売却",
    "technical_only": "📈スコア順",
}

# エントリー方式（高値掴み防止）のラベル
ENTRY_TYPE_LABELS = {
    "breakout_chase": "🚀追いかけ",
    "pullback_wait": "🎣押し目待ち",
    "probe_only": "🔍打診のみ",
    "wait": "⏸見送り",
}
# 過熱度のラベル
OVERHEAT_LABELS = {
    "low": "低",
    "moderate": "中",
    "strong": "強",
    "extreme": "極",
}


def _normalize_entry_type(v):
    """AIのentry_type（自由文含む）を正規の4区分へ寄せる。未知はNone。"""
    if not v:
        return None
    s = str(v).strip().lower()
    if s in F.ENTRY_TYPES:
        return s
    if any(k in s for k in ("押し目", "pullback", "待ち")):
        return "pullback_wait"
    if any(k in s for k in ("追い", "chase", "breakout", "成行", "上抜")):
        return "breakout_chase"
    if any(k in s for k in ("打診", "probe", "小口")):
        return "probe_only"
    if any(k in s for k in ("見送", "wait", "様子")):
        return "wait"
    return None


def _feedback_delta(overheat_level, fb):
    """週次レビューの実績に基づく過熱度別のスコア補正量（上限クランプ済み）。"""
    if not fb or not fb.get("enabled"):
        return 0.0
    d = (fb.get("overheat_delta") or {}).get(overheat_level, 0.0) or 0.0
    mx = abs(float(fb.get("max_delta", 3.0) or 3.0))
    return max(-mx, min(mx, float(d)))


def build_recommendations(pool, fund_map, ai_map, news_map, params, date, regime=None, earnings_map=None):
    picks = []
    ai = params.get("ai", {})
    # 表示する推奨の最大件数（旧キー weekly_top_picks も後方互換で読む）
    limit = ai.get("max_picks", ai.get("weekly_top_picks", 5))

    overall = None
    ai_stocks = []
    if isinstance(ai_map, dict):
        overall = ai_map.get("overall")
        ai_stocks = ai_map.get("stocks") or []
    pool_codes = {r["code"] for r in pool}
    ai_by_code = {s.get("code"): s for s in ai_stocks if s.get("code") in pool_codes}

    # 週次レビューの実績に基づく過熱度別スコア補正（Phase B・上限クランプ済み）
    fb = params.get("weekly_feedback") or {}
    fb_enabled = bool(fb.get("enabled"))
    delta_by_code = {}
    if fb_enabled:
        for r in pool:
            plan = F.compute_entry_plan(r.get("ctx") or {}, params)
            delta_by_code[r["code"]] = _feedback_delta(plan.get("overheat_level"), fb)

    def sort_key(r):
        item = ai_by_code.get(r["code"])
        verdict = item.get("verdict") if item else None
        v_pri = VERDICT_PRIORITY.get(verdict, 9)
        rank = _ai_rank(item) if item else None
        rank_val = rank if rank is not None else 10 ** 9
        # 検証済みスコアを主軸にし、AI順位は同スコア帯のタイブレーク（AIは補助）
        return (
            v_pri,
            -(r["score"] + delta_by_code.get(r["code"], 0.0)),
            rank_val,
            -r.get("val_ratio_5d", 0),
            -r.get("avg_val_5d", 0),
        )

    ordered = sorted(pool, key=sort_key)

    portfolio = params.get("portfolio", {})
    risk_pct = portfolio.get("risk_per_trade_pct", 1.0)
    ref_cap = portfolio.get("reference_capital_jpy", 1000000)
    max_risk_jpy = portfolio.get("max_risk_per_trade_jpy")
    max_per_sector = portfolio.get("max_per_sector")
    min_lot = max(1, int(portfolio.get("min_lot", 100)))
    odd_lot_allowed = bool(portfolio.get("odd_lot_allowed", False))
    max_pos_pct = portfolio.get("max_position_pct")
    max_pos_jpy = (ref_cap * (float(max_pos_pct) / 100.0)) if max_pos_pct else None
    eg = params.get("entry_guard", {})
    earnings_map = earnings_map or {}

    # AI実行時は verdict=recommend のみを「推奨」として採用する（件数は無理に埋めない）。
    # AIなし（技術実行）はスコア上位を技術候補として扱う。
    if ai_by_code:
        candidates = [r for r in ordered if (ai_by_code.get(r["code"]) or {}).get("verdict") == "recommend"]
    else:
        candidates = ordered

    # 業種集中の上限（max_per_sector）を守りつつ、順位の高い銘柄から採用する
    selected = []
    sector_counts = {}
    for r in candidates:
        if len(selected) >= limit:
            break
        sec = r.get("sector") or "その他"
        if max_per_sector and sector_counts.get(sec, 0) >= max_per_sector:
            continue
        selected.append(r)
        if max_per_sector:
            sector_counts[sec] = sector_counts.get(sec, 0) + 1

    for r in selected:
        item = ai_by_code.get(r["code"]) or {}
        tier = F.tier_for_price(r["price"], params["price_tiers"]) or {}
        ctx = r.get("ctx") or {}
        atr_mult = tier.get("atr_sl_mult", 2.0)

        # 高値掴み防止: 過熱度からエントリー方式を決定（AI優先、欠落時はルール）
        plan = F.compute_entry_plan(ctx, params)
        entry_type = _normalize_entry_type(item.get("entry_type")) or plan["suggested_entry_type"]
        downgraded = False
        if entry_type == "breakout_chase" and plan["overheat_level"] in ("strong", "extreme"):
            # 強い過熱下での成行追いかけは打診へ格下げ（イナゴ買い防止の安全網）
            entry_type = "probe_only"
            downgraded = True
        entry_price = _to_num(item.get("entry_price"))
        if downgraded or entry_price is None:
            entry_price = plan["entry_price"]

        # エグジットは「ルール基本」: price_tiers（最適化済み係数）で算出。AI値は advice に参照保持。
        tp_price = int(round(r["price"] * (1 + tier.get("tp_pct", 0.12))))
        if r["atr14"]:
            sl_price = int(round(r["price"] - atr_mult * r["atr14"]))
        else:
            sl_price = _to_num(item.get("sl_price"))

        # リスク・資金上限ベースの推奨サイズ（odd_lot_allowed=False なら単元株 min_lot 刻み、買えない場合は 0）。
        stop_dist = (r["price"] - sl_price) if (sl_price and r["price"] > sl_price) else None
        risk_budget_jpy = ref_cap * (risk_pct / 100.0)
        if max_risk_jpy is not None:
            risk_budget_jpy = min(risk_budget_jpy, float(max_risk_jpy))
        base_qty = int(risk_budget_jpy // stop_dist) if stop_dist else None
        if max_pos_jpy is not None and r["price"] and r["price"] > 0:
            cap_qty = int(max_pos_jpy // r["price"])
            base_qty = min(base_qty, cap_qty) if base_qty is not None else cap_qty
        qty_factor = eg.get("probe_qty_factor", 0.5) if entry_type == "probe_only" else 1.0
        raw_qty = int(base_qty * qty_factor) if base_qty is not None else None
        if raw_qty is None:
            suggested_qty = None
        elif odd_lot_allowed:
            suggested_qty = raw_qty
        else:
            suggested_qty = (raw_qty // min_lot) * min_lot

        verdict = item.get("verdict") or "technical_only"
        ed = earnings_map.get(r["code"]) or {}

        picks.append({
            "code": r["code"],
            "name": r["name"],
            "sector": r["sector"],
            "sector_color": item.get("sector_color"),
            "sector_above_sma25_pct": item.get("sector_above_sma25_pct"),
            "price": r["price"],
            "score": r["score"],
            "feedback_delta": delta_by_code.get(r["code"], 0.0),
            "tier": r["tier"],
            "verdict": verdict,
            "rank": _ai_rank(item),
            "committee_verdict": item.get("committee_verdict"),
            "catalyst_quality": item.get("catalyst_quality"),
            "priced_in_risk": item.get("priced_in_risk"),
            "committee_notes": item.get("committee_notes"),
            "advice": item or None,
            "fundamentals": fund_map.get(r["code"]),
            "entry_type": entry_type,
            "entry_type_label": ENTRY_TYPE_LABELS.get(entry_type, entry_type),
            "entry_zone_low": plan["entry_zone_low"],
            "entry_zone_high": plan["entry_zone_high"],
            "entry_wait_days": plan.get("wait_days"),
            "overheat_level": plan["overheat_level"],
            "overheat_label": OVERHEAT_LABELS.get(plan["overheat_level"], plan["overheat_level"]),
            "overheat_flags": plan["overheat_flags"],
            "rsi14": ctx.get("rsi14"),
            "dist_sma5_pct": ctx.get("dist_sma5_pct"),
            "dist_sma25_pct": ctx.get("dist_sma25_pct"),
            "pos_52w": ctx.get("pos_52w"),
            "run_up_days": ctx.get("run_up_days"),
            "gap_pct": ctx.get("gap_pct"),
            "atr_pct": ctx.get("atr_pct"),
            "entry_strategy": item.get("entry_strategy"),
            "entry_price": entry_price,
            "support": _to_num(item.get("support")) if item.get("support") is not None else ctx.get("support_20d"),
            "resistance": _to_num(item.get("resistance")) if item.get("resistance") is not None else ctx.get("resistance_20d"),
            "tp_price": tp_price,
            "sl_price": sl_price,
            "ai_tp_price": _to_num(item.get("tp_price")),
            "ai_sl_price": _to_num(item.get("sl_price")),
            "atr_sl_mult": atr_mult,
            "stop_distance": stop_dist,
            "suggested_qty": suggested_qty,
            "trailing_plan": item.get("trailing_plan") or f"ATR{atr_mult}倍のトレーリング（{atr_mult}×ATRを下値に切上げ）",
            "earnings_date": ed.get("date") if isinstance(ed, dict) else ed,
            "earnings_soon": bool(ed.get("soon")) if isinstance(ed, dict) else False,
            "news_note": item.get("news_note"),
            "news_headlines": news_map.get(r["code"]) or [],
            "max_hold_days": tier.get("max_hold_days", 14),
            "gc_days": r["gc_days"],
            "pattern_summary": r.get("pattern_summary"),
            "val_ratio_5d": r["val_ratio_5d"],
            "avg_val_5d": r["avg_val_5d"],
            "atr14": r["atr14"],
            "warnings": r["warnings"],
        })

    return {
        "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
        "date": date,
        "version": params.get("version"),
        "score_version": SCORE_VERSION,
        "experiment_id": SCORE_EXPERIMENT,
        "regime": regime,
        "portfolio_guide": {
            "max_positions": portfolio.get("max_positions", 5),
            "max_per_sector": max_per_sector,
            "risk_per_trade_pct": risk_pct,
            "max_risk_per_trade_jpy": max_risk_jpy,
            "reference_capital_jpy": ref_cap,
        },
        "overall": overall,
        "picks": picks,
    }


def update_ai_latest(ai_map, date, news_map=None):
    if not isinstance(ai_map, dict):
        return
    stocks = ai_map.get("stocks") or []
    if not stocks:
        return
    news_map = news_map or {}
    latest = {}
    if os.path.exists(AI_LATEST_PATH):
        try:
            with open(AI_LATEST_PATH, "r", encoding="utf-8") as f:
                latest = json.load(f)
        except Exception:
            latest = {}
    now = _jst_now().strftime("%Y-%m-%dT%H:%M:%S")
    for s in stocks:
        code = s.get("code")
        if code:
            latest[code] = {**s, "date": date, "updated_at": now, "prompt_version": PROMPT_VERSION,
                            "news_headlines": news_map.get(code) or []}
    with open(AI_LATEST_PATH, "w", encoding="utf-8") as f:
        json.dump(latest, f, ensure_ascii=False, indent=2)
    print(f">> 最新AI戦略インデックスを更新: {AI_LATEST_PATH}（{len(latest)} 銘柄）")


def save_picks_snapshot(target_date, recommendations, pool, ai_map, is_ai):
    """日次の採用ピックと候補プールを保存する（週次答え合わせ用）。

    これまで recommendations.json は毎日上書きされ、過去に「何を推薦したか」が
    失われていた。週次の答え合わせ・校正に使うため、実行時点のスナップショットを
    docs/picks/{date}.json に残す（日付ごとに1ファイル・上書き可）。
    AI実行時は同日の技術スナップショットをAI版で上書きする。
    """
    os.makedirs(PICKS_DIR, exist_ok=True)
    path = os.path.join(PICKS_DIR, f"{target_date}.json")

    # 同日に AI 実行済みのスナップショットがある場合、後続の技術実行で
    # 上書きしない（AI判定・順位を週次レビューの校正に残すため）。
    if not is_ai and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                existing = json.load(f)
            if existing.get("source") == "ai":
                print(f">> ピックスナップショットはAI版を保持: {path}")
                return
        except Exception:
            pass

    pool_records = []
    for r in (pool or []):
        ctx = r.get("ctx") or {}
        pool_records.append({
            "code": r.get("code"),
            "name": r.get("name"),
            "sector": r.get("sector"),
            "score": r.get("score"),
            "price": r.get("price"),
            "atr14": r.get("atr14"),
            "rsi14": ctx.get("rsi14"),
            "dist_sma25_pct": ctx.get("dist_sma25_pct"),
            "pos_52w": ctx.get("pos_52w"),
            "pattern_summary": r.get("pattern_summary"),
        })

    ai_records = []
    if isinstance(ai_map, dict):
        for s in (ai_map.get("stocks") or []):
            if not s.get("code"):
                continue
            ai_records.append({
                "code": s.get("code"),
                "rank": s.get("rank"),
                "verdict": s.get("verdict"),
                "entry_type": s.get("entry_type"),
            })

    snapshot = {
        "date": target_date,
        "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
        "source": "ai" if is_ai else "technical",
        "version": (recommendations or {}).get("version"),
        "prompt_version": PROMPT_VERSION,
        "score_version": SCORE_VERSION,
        "experiment_id": SCORE_EXPERIMENT,
        "regime": (recommendations or {}).get("regime"),
        "portfolio_guide": (recommendations or {}).get("portfolio_guide"),
        "overall": (recommendations or {}).get("overall"),
        "picks": (recommendations or {}).get("picks") or [],
        "picks_in_range": (recommendations or {}).get("picks_in_range") or [],
        "range": (recommendations or {}).get("range"),
        "pool": pool_records,
        "ai_stocks": ai_records,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False)
    print(f">> ピックスナップショット保存: {path}（picks {len(snapshot['picks'])} / pool {len(pool_records)} / ai {len(ai_records)}）")


def save_to_sqlite(all_stocks, target_date):
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS daily_stocks (
            date TEXT, code TEXT, name TEXT, market TEXT, sector TEXT,
            price REAL, graham_price REAL, discount_rate REAL, mix_index REAL,
            per REAL, pbr REAL, roe REAL, op_margin REAL, div_yield REAL,
            is_mini INTEGER DEFAULT 1,
            gc_days INTEGER, avg_val_5d INTEGER, val_ratio_5d REAL,
            sma5 INTEGER, sma25 INTEGER, low_5d INTEGER, high_20d INTEGER,
            score REAL, PRIMARY KEY (date, code)
        )
    """)

    for col, col_type in [("gc_days", "INTEGER"), ("avg_val_5d", "INTEGER"), ("val_ratio_5d", "REAL"),
                          ("sma5", "INTEGER"), ("sma25", "INTEGER"), ("low_5d", "INTEGER"),
                          ("high_20d", "INTEGER"), ("score", "REAL")]:
        try:
            c.execute(f"ALTER TABLE daily_stocks ADD COLUMN {col} {col_type}")
        except Exception:
            pass

    for s in all_stocks:
        c.execute(
            """
            INSERT OR REPLACE INTO daily_stocks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
            (
                target_date, s["code"], s["name"], s["market"], s["sector"],
                s["price"], s["graham_price"], s["discount_rate"], s["mix_index"],
                s["per"], s["pbr"], s["roe"], s["op_margin"], s["div_yield"],
                1 if s.get("is_mini") else 0, s.get("gc_days"), s.get("avg_val_5d"),
                s.get("val_ratio_5d"), s.get("sma5"), s.get("sma25"), s.get("low_5d"),
                s.get("high_20d"), s.get("score"),
            ),
        )
    conn.commit()
    conn.close()
    print(f">> SQLite DB ({DB_PATH}) に [{target_date}] 分 {len(all_stocks)} 件保存しました。")


def fetch_market_regime(sma_days=200):
    """地合い判定: TOPIX ETF(1306.T) が長期線より上か（risk-on/off）。"""
    try:
        df = yf.download("1306.T", period="2y", auto_adjust=True, progress=False)
        if df is None or len(df) < sma_days:
            return None
        close = df["Close"]
        if isinstance(close, pd.DataFrame):
            close = close.iloc[:, 0]
        close = close.dropna()
        if len(close) < sma_days:
            return None
        sma = close.rolling(sma_days).mean()
        return {
            "ticker": "1306.T",
            "close": round(float(close.iloc[-1]), 1),
            "sma": round(float(sma.iloc[-1]), 1),
            "sma_days": sma_days,
            "risk_on": bool(close.iloc[-1] > sma.iloc[-1]),
        }
    except Exception as e:
        print(f">> 地合い判定の取得失敗: {e}")
        return None


def _days_until(date_str, base_date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        b = datetime.strptime(base_date_str, "%Y-%m-%d")
        return (d - b).days
    except Exception:
        return None


def save_earnings_json(earnings_map, target_date):
    """決算接近の警告用データを docs/earnings.json に保存する。"""
    items = {}
    for code, edate in earnings_map.items():
        du = _days_until(edate, target_date)
        items[code] = {"date": edate, "days_until": du, "soon": bool(du is not None and 0 <= du <= EARNINGS_HORIZON_DAYS)}
    data = {
        "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
        "date": target_date,
        "horizon_days": EARNINGS_HORIZON_DAYS,
        "items": items,
    }
    with open(EARNINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    soon = sum(1 for v in items.values() if v["soon"])
    print(f">> 決算データを保存: {EARNINGS_PATH}（取得 {len(items)} 銘柄 / 接近 {soon} 銘柄）")
    return data


def _write_history_file(base_noext, payload_obj):
    """日別JSONを gzip 保存する（検証つき）。検証失敗時は平文 .json にフォールバック。

    容量対策。読み手（フロント/週次）は .json.gz 優先＋.json フォールバックで読む。
    """
    gz_path = base_noext + ".json.gz"
    plain_path = base_noext + ".json"
    try:
        raw = json.dumps(payload_obj, ensure_ascii=False).encode("utf-8")
        blob = gzip.compress(raw, compresslevel=6)
        with open(gz_path, "wb") as f:
            f.write(blob)
        # 検証: 解凍して JSON として読めるか（壊れた .gz を残さない）
        with open(gz_path, "rb") as f:
            back = gzip.decompress(f.read())
        json.loads(back.decode("utf-8"))
        if os.path.exists(plain_path):
            os.remove(plain_path)
        return "gz"
    except Exception as e:
        print(f">> ⚠️ gzip保存に失敗。平文で保存します: {e}")
        try:
            if os.path.exists(gz_path):
                os.remove(gz_path)
        except OSError:
            pass
        with open(plain_path, "w", encoding="utf-8") as f:
            json.dump(payload_obj, f, ensure_ascii=False)
        return "plain"


def _prune_history(keep_days):
    """古い日別JSON(.json/.json.gz)を削除して保持期間を制限する（容量対策）。

    週次レビューが遡るのは最大5週のため、既定90営業日で十分。
    バックテストは docs/history を参照しない（独自キャッシュを使用）。
    """
    try:
        keep_days = int(keep_days)
    except (TypeError, ValueError):
        return
    if keep_days <= 0:
        return
    cutoff = (_jst_now().date() - timedelta(days=keep_days))
    removed = 0
    retained = set()
    for name in os.listdir(HISTORY_DIR):
        m = re.match(r"^(\d{4}-\d{2}-\d{2})\.json(\.gz)?$", name)
        if not m:
            continue
        date_str = m.group(1)
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if d < cutoff:
            try:
                os.remove(os.path.join(HISTORY_DIR, name))
                removed += 1
            except OSError:
                pass
        else:
            retained.add(date_str)
    if removed:
        retained_sorted = sorted(retained, reverse=True)
        with open(os.path.join(HISTORY_DIR, "dates.json"), "w", encoding="utf-8") as f:
            json.dump(retained_sorted, f, ensure_ascii=False)
        print(f">> 古い日別JSONを削除: {removed}件（保持 {keep_days}日）")


def save_sector_colors_json(sector_colors, target_date, params=None):
    """業種の色を docs/sector_colors.json に保存する（画面表示・検証用）。"""
    cfg = (params or {}).get("sector_color") or {}
    doc = {
        "date": target_date,
        "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
        "config": {
            k: cfg.get(k)
            for k in ("green_min_pct", "yellow_min_pct", "block_red_in_recommend", "review_after")
        },
        "colors": sector_colors,
    }
    try:
        with open(SECTOR_COLORS_PATH, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        print(f">> 業種の色を保存: {SECTOR_COLORS_PATH}（{len(sector_colors)}業種）")
    except Exception as e:  # noqa: BLE001
        print(f">> ⚠️ 業種の色の保存に失敗: {e}")

    review_after = cfg.get("review_after")
    if review_after:
        try:
            ra = datetime.strptime(str(review_after), "%Y-%m-%d").date()
            if _jst_now().date() >= ra:
                print(f">> ⚠️ セクター色の見直し時期です（{review_after}）。閾値と効果を確認してください。")
        except ValueError:
            pass


def save_history_json(all_stocks, target_date, regime=None, portfolio=None, keep_days=None):
    os.makedirs(HISTORY_DIR, exist_ok=True)

    serializable = []
    for s in all_stocks:
        item = {k: v for k, v in s.items()}
        serializable.append(item)

    modes = []
    for base_noext in (os.path.join(HISTORY_DIR, target_date), os.path.join(HISTORY_DIR, "latest")):
        modes.append(_write_history_file(base_noext, serializable))
    print(f">> 日別JSONを保存（{','.join(modes)}）")

    dates_file = os.path.join(HISTORY_DIR, "dates.json")
    existing_dates = []
    if os.path.exists(dates_file):
        try:
            with open(dates_file, "r", encoding="utf-8") as f:
                existing_dates = json.load(f)
        except Exception:
            pass
    if target_date not in existing_dates:
        existing_dates.append(target_date)
    existing_dates.sort(reverse=True)
    with open(dates_file, "w", encoding="utf-8") as f:
        json.dump(existing_dates, f, ensure_ascii=False)

    meta = {"date": target_date, "generated_at": _jst_now().strftime("%Y-%m-%dT%H:%M:%S"),
            "score_version": SCORE_VERSION, "experiment_id": SCORE_EXPERIMENT,
            "regime": regime, "portfolio": portfolio}
    with open(os.path.join(HISTORY_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)

    print(f">> 日別履歴 (docs/history/{target_date}.json[.gz]) と meta.json を保存しました。")
    _prune_history(keep_days)


def send_recommendations_to_discord(recommendations, added_count, updated_count, target_date, webhook_url, is_ai=False):
    """スコア（技術）または AI 順位で並んだ推薦ランキングを Discord へ通知する。"""
    if not webhook_url:
        return
    now_str = _jst_now().strftime("%Y-%m-%d %H:%M")
    rec = recommendations or {}
    picks = rec.get("picks") or []
    range_picks = rec.get("picks_in_range") or []
    range_meta = rec.get("range") or {}
    regime = rec.get("regime") or {}
    state = "risk-on" if regime.get("risk_on") else ("risk-off" if regime else "-")
    overall = rec.get("overall")
    web = "👉 Webスクリーナー: https://mrkm3845-web.github.io/Stock_app/"

    def _post(content):
        try:
            requests.post(webhook_url, json={"content": content}, timeout=10)
        except Exception:
            pass

    def _range_label():
        lo, hi = range_meta.get("min_price"), range_meta.get("max_price")
        try:
            lo = float(lo) if lo not in (None, "") else None
            hi = float(hi) if hi not in (None, "") else None
        except (TypeError, ValueError):
            lo = hi = None
        if lo and hi:
            return f"¥{int(lo):,}〜¥{int(hi):,}（口座枠）"
        if hi:
            return f"¥{int(hi):,}以下（100株口座枠）"
        if lo:
            return f"¥{int(lo):,}以上"
        return "価格レンジ内"

    def _pick_block(p, i):
        advice = p.get("advice") or {}
        rank = p.get("rank")
        rank_label = f"{rank}位" if rank is not None else f"{i}位"
        verdict = VERDICT_LABELS.get(p.get("verdict"), p.get("verdict") or "-")
        et = p.get("entry_type_label") or ENTRY_TYPE_LABELS.get(p.get("entry_type"), "")
        header = f"{verdict} (score {p.get('score')})"
        if et:
            header += f" / {et}"
        if p.get("overheat_level") and p.get("overheat_level") != "low":
            header += f" / 過熱:{p.get('overheat_label')}"
        s = (f"\n**{rank_label} `{p.get('code')}` {_truncate_text(p.get('name'), 12)}** {header}\n")
        line = f"　株価 {_fmt_yen(p.get('price'))}"
        if p.get("entry_price") is not None:
            if p.get("entry_type") == "pullback_wait":
                line += f" → 押し目 {_fmt_yen(p.get('entry_price'))} 待ち"
            elif p.get("entry_type") == "probe_only":
                line += f" → 打診 {_fmt_yen(p.get('entry_price'))}"
            elif p.get("entry_type") == "wait":
                line += f" → 様子見（押し目 {_fmt_yen(p.get('entry_price'))}）"
            else:
                line += f" → エントリー {_fmt_yen(p.get('entry_price'))}"
        line += f" / 利確 {_fmt_yen(p.get('tp_price'))} / 損切 {_fmt_yen(p.get('sl_price'))}"
        if p.get("suggested_qty"):
            line += f" / 推奨 {int(p['suggested_qty'])}株"
        elif p.get("suggested_qty") == 0:
            line += " / 100株枠外（参考）"
        s += line + "\n"
        reason = advice.get("reason") or p.get("news_note")
        if reason:
            s += f"　{_truncate_text(reason, 90)}\n"
        cv_labels = {
            "approve_strong": "🔥合議:強",
            "approve": "✅合議:可",
            "hold_watch": "🔍合議:慎重",
            "reject": "🛑合議:拒否",
        }
        cv = p.get("committee_verdict")
        cn = p.get("committee_notes") or {}
        if cv:
            cv_txt = cv_labels.get(cv, cv)
            bull_txt = _truncate_text(cn.get("bull") or "", 45)
            bear_txt = _truncate_text(cn.get("bear") or "", 45)
            detail_parts = [x for x in (f"攻め:{bull_txt}" if bull_txt else "", f"反証:{bear_txt}" if bear_txt else "") if x]
            s += f"　{cv_txt}" + (f"（{' / '.join(detail_parts)}）" if detail_parts else "") + "\n"
        if p.get("earnings_soon"):
            s += f"　⚠️ 決算接近 ({p.get('earnings_date')})\n"
        return s

    # 全体・レンジとも推奨0件の日は「本日は推奨なし」を明示して通知する
    if not picks and not range_picks:
        if is_ai:
            msg = f"📊 **【AI推奨（本日）】** ({now_str})\n"
            msg += f"📅 対象営業日: **`{target_date}`** (地合い: {state})\n"
            msg += "🤖 本日はAI推奨（recommend）はありません（様子見）。\n"
            if overall:
                msg += f"総評: {_truncate_text(overall, 220)}\n"
            msg += f"\n{web}"
            _post(msg)
        return

    # 通常実行でデータ更新が無い場合は、順位も変わらないため簡潔な通知に留める（AI実行時は毎回通知）。
    if not is_ai and added_count == 0 and updated_count == 0:
        msg = (
            f"☕ **【株価データ変更なし】** ({now_str})\n"
            f"対象日: `{target_date}` ➔ 本日の更新はすでに完了済み、または市場データ更新待ちです。\n"
            f"{web}"
        )
        _post(msg)
        return
    title = "📊 **【AI推奨（本日）】**" if is_ai else "📊 **【技術スコア ランキング】**"
    msg = f"{title} ({now_str})\n"
    msg += f"📅 対象営業日: **`{target_date}`** (新規: +{added_count} / 更新: {updated_count} / 地合い: {state})\n"
    if overall:
        msg += f"🤖 総評: {_truncate_text(overall, 180)}\n"
    if not picks:
        msg += "🤖 全体の推奨（recommend）はありません。\n"

    for i, p in enumerate(picks, start=1):
        msg += _pick_block(p, i)

    if range_picks:
        msg += f"\n---\n🎯 **{_range_label()} の推奨（{len(range_picks)}件）**\n"
        for i, p in enumerate(range_picks[:5], start=1):
            msg += _pick_block(p, i)

    msg += f"\n{web}"
    if len(msg) > 1900:
        msg = msg[:1890] + "\n…（省略）"
    _post(msg)


def _read_history_file(base_noext):
    """docs/history/{date}.json.gz（優先）または .json を読み込む。"""
    gz_path = f"{base_noext}.json.gz"
    if os.path.exists(gz_path):
        try:
            with gzip.open(gz_path, "rt", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    json_path = f"{base_noext}.json"
    if os.path.exists(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None


def _diff_counts(target_date, new_batch):
    """前回データとの差分（新規数・更新数）を通知用に算出する（データは全件上書き保存）。"""
    target_base = os.path.join(HISTORY_DIR, str(target_date))
    latest_base = os.path.join(HISTORY_DIR, "latest")

    existing = _read_history_file(target_base)
    if existing is None:
        existing = _read_history_file(latest_base)
    if not isinstance(existing, list):
        existing = []

    prev = {s["code"]: s for s in existing if isinstance(s, dict) and "code" in s}
    added = sum(1 for s in new_batch if s["code"] not in prev)
    updated = sum(1 for s in new_batch if s["code"] in prev and prev[s["code"]] != s)
    return added, updated


# ---------------------------------------------------------------- main
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--markets", nargs="+", default=["プライム", "スタンダード"])
    parser.add_argument("--max-stocks", type=int, default=None, help="テスト用に銘柄数を制限")
    parser.add_argument("--ai", action="store_true", help="AI分析を実行する（AI専用実行でのみ指定）")
    parser.add_argument("--force-ai", action="store_true", help="既存の当日AI分析を無視して再実行・上書きする")
    parser.add_argument("--no-discord", action="store_true", help="Discord通知をスキップ")
    parser.add_argument("--min-price", type=float, default=None, help="株価フィルターの下限（指定時は有効化）")
    parser.add_argument("--max-price", type=float, default=None, help="株価フィルターの上限（指定時は有効化）")
    parser.add_argument("--offline", action="store_true", help="テスト用: ネットワークを使わずローカルキャッシュのみ")
    parser.add_argument("--date", default=None, help="テスト用: 対象日を上書き (YYYY-MM-DD)")
    args = parser.parse_args()

    global OFFLINE
    OFFLINE = bool(args.offline)
    params = load_strategy_params()
    # 株価フィルターのCLI上書き（strategy_params.json を編集せずに試せる）
    if args.min_price is not None or args.max_price is not None:
        pf = params.setdefault("price_filter", {})
        if args.min_price is not None:
            pf["min_price"] = args.min_price
        if args.max_price is not None:
            pf["max_price"] = args.max_price
        pf["enabled"] = True
        print(f">> 株価フィルター（CLI上書き）: {pf.get('min_price')}〜{pf.get('max_price')}円")
    stock_list = fetch_jpx_stock_list(args.markets)
    if not stock_list:
        print("❌ 銘柄リストが取得できませんでした。")
        return
    if args.max_stocks:
        stock_list = stock_list[: args.max_stocks]

    date = args.date or get_target_date_str()
    if not is_market_open_day(date):
        print(f">> 【{date}】は非営業日（土日祝・取引所休場）のため処理をスキップします。")
        return

    results = scan_market_merged(stock_list, params)
    if not results:
        print(">> ⚠️ 有効銘柄が0件のため、既存データを上書きしません。")
        return

    added, updated = _diff_counts(date, results)
    print(f">> 【{date}】全件スキャン: {len(results)} 件 (新規 +{added}, 更新 {updated})")

    save_to_sqlite(results, date)
    regime = None if OFFLINE else fetch_market_regime()
    if regime is None:
        meta_path = os.path.join(HISTORY_DIR, "meta.json")
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    prev_regime = (json.load(f) or {}).get("regime")
                if isinstance(prev_regime, dict) and prev_regime.get("close") is not None:
                    regime = dict(prev_regime)
                    regime["stale_fallback"] = True
                    print(f">> 地合い: 取得失敗のため前回値を引き継ぎ ({regime.get('close')} vs SMA{regime.get('sma_days')} {regime.get('sma')})")
            except Exception:
                pass
    if regime:
        state = "risk-on" if regime["risk_on"] else "risk-off"
        print(f">> 地合い: {state} ({regime['ticker']} {regime['close']} vs SMA{regime['sma_days']} {regime['sma']})")
    save_history_json(results, date, regime, params.get("portfolio"), params.get("history_keep_days"))

    # ---- AI ステージ（母集団ごとに順位付け） ----
    pool = build_pool(results, params)
    range_pool = build_price_range_pool(results, params)
    if range_pool:
        pf = params.get("price_filter") or {}
        print(f">> AI候補プール: 全体 {len(pool)} 銘柄 / 価格レンジ {pf.get('min_price')}〜{pf.get('max_price')}円 {len(range_pool)} 銘柄")
    else:
        print(f">> AI候補プール: {len(pool)} 銘柄")

    # fund_map は両母集団のコードを網羅する（レンジ専用プールの銘柄も含む）
    pool_codes = {r["code"] for r in pool} | {r["code"] for r in range_pool}
    fund_map = {
        r["code"]: {"per": r["per"], "pbr": r["pbr"], "roe": r["roe"],
                    "op_margin": r["op_margin"], "div_yield": r["div_yield"]}
        for r in results if r["code"] in pool_codes
    }

    ai_map = None
    range_ai_map = None
    news_map = {}
    # 業種の色（テクニカル3色）。全銘柄で数え、赤は推奨から外す。
    sector_colors = sector_color_map(results, params)
    save_sector_colors_json(sector_colors, date, params)
    if args.ai and params.get("ai", {}).get("enabled"):
        # ニュースは両母集団ぶんを一度に取得（コードで重複排除）
        news_pool = list({r["code"]: r for r in (pool + range_pool)}.values())
        news_map = fetch_news_for_pool(news_pool, params)
        ai_map = analyze_pool_with_ai(pool, fund_map, news_map, params, date, args.force_ai, "", sector_colors)
        if range_pool:
            range_ai_map = analyze_pool_with_ai(range_pool, fund_map, news_map, params, date, args.force_ai, "_range", sector_colors)

        # Stage 2.5: Gemini Google Search Grounding で推奨・上位候補の次回決算日・IR・悪材料を裏取り
        pool_by_code = {r["code"]: r for r in (pool + range_pool)}
        ground_targets = []
        for amap in (ai_map, range_ai_map):
            if isinstance(amap, dict):
                for s in sorted(amap.get("stocks") or [], key=lambda x: (x.get("verdict") != "recommend", _ai_rank(x) or 999)):
                    c = s.get("code")
                    if c and c in pool_by_code:
                        ground_targets.append(pool_by_code[c])
        grounding_by_code = ground_candidates_with_gemini(ground_targets, date, params, force_ai=args.force_ai)
        if grounding_by_code:
            apply_grounding_filter(results, ai_map, range_ai_map, grounding_by_code, date, params)
        if ai_map:
            update_ai_latest(ai_map, date, news_map)

    # 決算日はスキャン時に取得した info から抽出済み（追加通信なし）。プール限定でなく全銘柄を対象にする。
    earnings_map = {r["code"]: r["earnings_date"] for r in results if r.get("earnings_date")}
    earnings_items = save_earnings_json(earnings_map, date)["items"] if earnings_map else {}

    recommendations = build_recommendations(pool, fund_map, ai_map, news_map, params, date, regime, earnings_items)
    # 第2母集団（価格レンジ内）の推奨を併記する
    pf = params.get("price_filter") or {}
    if range_pool:
        range_rec = build_recommendations(range_pool, fund_map, range_ai_map, news_map, params, date, regime, earnings_items)
        recommendations["picks_in_range"] = range_rec.get("picks") or []
        # レンジAIが返した全候補（順位順）をフロントに渡す（推奨＋様子見を確実性順で表示するため）
        range_stocks = []
        if isinstance(range_ai_map, dict):
            for s in (range_ai_map.get("stocks") or []):
                if s.get("code"):
                    range_stocks.append({
                        "code": s.get("code"),
                        "rank": s.get("rank"),
                        "verdict": s.get("verdict"),
                        "entry_type": s.get("entry_type"),
                        "reason": s.get("reason"),
                        "sector_color": s.get("sector_color"),
                        "sector_above_sma25_pct": s.get("sector_above_sma25_pct"),
                    })
            range_stocks.sort(key=lambda x: (x.get("rank") is None, x.get("rank") if x.get("rank") is not None else 10 ** 9))
        recommendations["range"] = {
            "enabled": True,
            "min_price": pf.get("min_price"),
            "max_price": pf.get("max_price"),
            "count": len(recommendations["picks_in_range"]),
            "overall": range_rec.get("overall"),
            "date": date,
            "stocks": range_stocks,
        }
        print(f">> 価格レンジ内の推奨: {len(recommendations['picks_in_range'])} 件（レンジAI候補 {len(range_stocks)} 件 / {pf.get('min_price')}〜{pf.get('max_price')}円）")
    else:
        recommendations["picks_in_range"] = []
        recommendations["range"] = {"enabled": False}

    rec_path = RECOMMENDATIONS_PATH if args.ai else TECHNICAL_REC_PATH
    # 推奨0件でも書き出し、前回の推奨が残らないようにする
    with open(rec_path, "w", encoding="utf-8") as f:
        json.dump(recommendations, f, ensure_ascii=False)
    print(f">> おすすめ出力: {rec_path}（全体 {len(recommendations.get('picks') or [])} 件 / レンジ {len(recommendations.get('picks_in_range') or [])} 件）")

    is_ai = bool(args.ai and params.get("ai", {}).get("enabled") and ai_map)
    save_picks_snapshot(date, recommendations, pool, ai_map, is_ai)

    if not args.no_discord:
        send_recommendations_to_discord(recommendations, added, updated, date, DISCORD_WEBHOOK_URL, is_ai)

    print(">> スクリーニング（main8）完了")
    for p in recommendations["picks"]:
        print(f"  - {p['code']} {p['name']} score={p['score']} rank={p.get('rank')} verdict={p['verdict']} entry={p.get('entry_type')} tp={p['tp_price']} sl={p['sl_price']}")


if __name__ == "__main__":
    main()
