# CHANGELOG（変更履歴）

> スクリーナー・バックテスト・スコア・AIプロンプト・パラメータ・ワークフロー・研究スクリプトの
> **挙動・仕様・パラメータ**の変更を、**日付（JST）ごと**に記録します。新しいものが上です。
> botの自動データ更新（`[skip ci]`）や誤字修正は含めません。
> 記録項目: **commit / 種別 / 変更 / 根拠・検証 / 影響・ロールバック / 関連**。
> 2026-10以前の概要および完了済みフェーズの過去ログは [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) を参照。

---

## 2026-12-30

### 取引記録ページ（`docs/journal.html`）の OCO・最大保有期限を作戦台帳（通知最新）に連動
- **commit**: この変更（取引記録ページの台帳連動・保有期限最新化）
- **種別**: フロント / UI / 運用整合
- **変更**:
  1. **[`docs/journal.html`](docs/journal.html) で `docs/strategy/active.json` を読み込み、保有中ポジションの OCO（`take_profit` / `stop`）と最大保有期限（`max_hold_until`）を自動連動**:
     - 基本は作戦台帳（通知・今日の作戦と同一）を最優先表示し、`台帳` バッジを付与。編集モーダル（✏️）で台帳値と異なる OCO を手動保存した銘柄のみ `oco_manual: true` として手動値を優先（`手動` バッジ・編集モーダルに「台帳値に戻す」ボタンを追加）。
     - `176.5` 円などの小数呼値を丸めずに表示・編集できるよう `fmtPrice()` と `step="any"` に対応。
  2. **旧ルールの「14日固定」を撤廃し、価格帯別最大保有日数へ対応**:
     - 列見出し・サブタイトル・決済理由・分析集計の「14日」固定文言を「保有期限」「期限手仕舞い」へ統一（過去データ `TIME_14` 互換維持）。
     - 台帳登録銘柄は `max_hold_until` 基準（当日以降で期限到来、残り3暦日以内で期限間近）、台帳外銘柄は `strategy_params.json` の価格帯別 `max_hold_days`（低位・中低位40日／中位〜値がさ20日）で判定。
  3. **500円未満の価格帯フォールバック不具合を修正**:
     - `tierForPrice()` で 500円未満の銘柄が末尾の値がさ帯（6,000円〜）にフォールバックしていた問題を修正し、最小価格帯（`low`）へ正しくフォールバックするようにした。
- **根拠・検証**:
  - 取引記録ページの OCO と保有期限が通知・今日の作戦とズレていた問題（例：ＬＩＮＥヤフー（4689）の14日時間切れ誤表示、ＮＴＴ（9432）の500円未満フォールバック）を解消するため。
  - Node.js で `docs/journal.html` のインライン JS 構文検証および `active.json` / `strategy_params.json` 実データに対する `resolvePositionPlan()` の動作検証（4689: 560/498・2027-01-06、4228: 820/715・2027-01-22、9432: 212/176.5・2027-01-29、手動優先、台帳外250円→40日）を実施して一致を確認。
  - `uv run --offline --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v` で 16 tests OK を確認。
- **影響・ロールバック**:
  - `docs/journal.html` のフロント表示とローカル保存（`localStorage`）のみ。既存 JSON スキーマや過去の取引記録データとの互換性は維持。戻す場合は該当コミットを `git revert`。
- **関連**: `docs/journal.html`, `PROJECT_STATUS.md`, `CHANGELOG.md`

### ブリーフィングの候補適格性・現在値RR／飛び乗り警戒の機械判定化と作戦台帳ルールの最新化
- **commit**: この変更（ブリーフィング候補判定の強化＋台帳ルール整合）
- **種別**: 運用 / AIブリーフィング / 作戦台帳 / テスト
- **変更**:
  1. **[`tools/daily_briefing.py`](tools/daily_briefing.py) に `evaluate_recommendation_candidate()` を新設し、コンテキストとプロンプトを強化**:
     - `docs/sector_colors.json` の最新業種別25日線上比率・色を直接読み込み、`market.red_sectors` / `market.relevant_sectors` および各候補の `sector_above_sma25_pct` / `sector_color` に反映。
     - 保有銘柄のセクター構成（`portfolio_state.held_sectors`）を集計し、新規候補（最大5件抽出）ごとに **赤セクター除外・保有セクター重複（`max_per_sector`）・100株予算上限・想定損失枠・決算5営業日前以内・AI警戒（`caution`）** を機械判定して `eligible` / `block_reasons` / `action_hint` を付与。
     - 現在値ベースの期待リスクリワード（`live_rr`）と推奨入口からの乖離率（`live_dist_from_entry_pct`）を算出し、`live_rr < 1.0` または `+2.0%` 以上上振れ時は `chase_warning=True`（「押し目待ち（成行飛び乗り禁止）」）を立てて自動整列（適格・飛び乗り警戒なし → 適格・押し目待ち → 見送り）。
     - システムプロンプトに、`eligible=true` 優先・`chase_warning=true` の飛び乗り厳禁・最新セクター数値優先のルールを明記。
  2. **[`docs/strategy/active.json`](docs/strategy/active.json) のルールと地合いメモを最新データへ整合**:
     - 2週間前の固定数値が残っていた `rules`（銀行1.3%・保険0.0%・旧リスクオフ基準）を最新データで判定する原則ルールへ刷新し、同一業種重複禁止と飛び乗り禁止（RR 1.0未満見送り）を明文化。`check_strategy_plan.py --mode eod --force` で `status.json` を整合確認。
  3. **自動テストと関連資料の更新**:
     - [`tests/test_daily_briefing.py`](tests/test_daily_briefing.py)（5件）を追加し、計16件の自動テスト PASS を確認。
     - [`PROJECT_STATUS.md`](PROJECT_STATUS.md)・[`docs/PLAN.md`](docs/PLAN.md) を同時更新。
- **根拠・検証**:
  - 2026-12-29夜〜12-30朝のDiscordブリーフィングで、台帳の古い固定ルール（金融見送り）と最新セクター色（保険業100.0%緑・銀行業29.9%赤）の矛盾により、夜（ＮＴＴ）と朝（東京海上）で推奨筆頭が逆転した事象、および急騰後のリスクリワード悪化局面（東京海上597円・RR<1.0）での飛び乗りリスクを構造的に解消するため。
  - `uv run --offline --no-project --python 3.11 python -m py_compile tools/daily_briefing.py tests/test_daily_briefing.py` 通過、`uv run --offline --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v` で 16 tests OK を確認。
- **影響・ロールバック**:
  - 既存JSONスキーマ（`active.json`・`recommendations.json`・`strategy_params.json`）の互換性維持。スコア式・パラメータへの影響なし。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py`, `docs/strategy/active.json`, `docs/strategy/status.json`, `tests/test_daily_briefing.py`, `PROJECT_STATUS.md`, `docs/PLAN.md`, `CHANGELOG.md`

---

## 2026-12-26

### 市場営業日に応じたDiscord通知の3層ポリシーを一元化（`common/market_calendar.py`）
- **commit**: この変更（通知の営業日3層制御の一元化）
- **種別**: 運用 / 通知制御 / テスト
- **変更**:
  1. **[`common/market_calendar.py`](common/market_calendar.py) を新設**:
     - 東証営業日判定（`is_tse_business_day`：土日・年末年始 12/31〜1/3 固定除外＋`pandas_market_calendars` JPX判定）、週内営業日判定（`has_tse_business_day_in_week`）、および通知3層ポリシー（`NotificationTier`：`TSE_BUSINESS_DAY_ONLY` / `WEEKLY_WITH_BUSINESS_DAYS` / `ALWAYS`）を単一情報源として実装。
  2. **全通知スクリプトとワークフロー・GASを3層ルールに統一**:
     - [`main8.py`](main8.py)・[`tools/daily_briefing.py`](tools/daily_briefing.py)・[`tools/check_strategy_plan.py`](tools/check_strategy_plan.py): 営業日判定を共通モジュールへ統合し、日次系通知を層1（東証営業日のみ）、台帳更新push通知（`--notify-plan`）を層3（常時通知）へ層別。特に `check_strategy_plan.py` の平日祝日 `eod` 誤発火の穴を解消。
     - [`back_tester/weekly_review.py`](back_tester/weekly_review.py): 週次通知を層2（当該週に東証営業日が1日以上ある場合のみ通知）へ統一。
     - [`.github/workflows/daily_main8_ai.yml`](.github/workflows/daily_main8_ai.yml) / [`plan_check_intraday.yml`](.github/workflows/plan_check_intraday.yml) / [`notify_plan_update.yml`](.github/workflows/notify_plan_update.yml): 固定休場日ガードと `pandas_market_calendars` 導入を統一。
     - [`tools/gas/trigger_workflows.gs`](tools/gas/trigger_workflows.gs): 土曜の週次レビュー予約に `hasTseBusinessDayInWeek_` を追加して3層ルールと整合。
  3. **自動テストと関連資料の更新**:
     - [`tests/test_market_calendar.py`](tests/test_market_calendar.py)（5件）を追加し、計11件の自動テスト PASS を確認。
     - [`docs/ops.html`](docs/ops.html)・[`PROJECT_STATUS.md`](PROJECT_STATUS.md)・[`docs/PLAN.md`](docs/PLAN.md) を同時更新。
- **根拠・検証**:
  - 従来は `main8.py`（JPX）・`daily_briefing.py`（XTKS）・`check_strategy_plan.py`（土日のみ・祝日判定なし）で判定が分散しており、平日祝日に作戦トリガー通知や無駄なActions起動が発生し得る構造だった。
  - `uv run --offline --no-project --python 3.11 python -m py_compile ...` 全6ファイル通過、および `uv run --offline --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v` で 11 tests OK を確認。
- **影響・ロールバック**:
  - 既存JSONスキーマ・スコア式・パラメータへの影響なし。GAS本番側への反映には `tools/gas/trigger_workflows.gs` の手動貼り付けが必要。戻す場合は該当コミットを `git revert`。
- **関連**: `common/market_calendar.py`, `main8.py`, `tools/check_strategy_plan.py`, `tools/daily_briefing.py`, `back_tester/weekly_review.py`, `.github/workflows/daily_main8_ai.yml`, `.github/workflows/plan_check_intraday.yml`, `.github/workflows/notify_plan_update.yml`, `tools/gas/trigger_workflows.gs`, `tests/test_market_calendar.py`, `docs/ops.html`, `PROJECT_STATUS.md`, `docs/PLAN.md`, `CHANGELOG.md`

---

## 2026-12-21

### DiscordブリーフィングのDeepSeekフォールバック優先順を `deepseek-flash` 優先へ変更
- **commit**: この変更（daily_briefing DeepSeekフォールバック順調整）
- **種別**: 運用 / AI設定
- **変更**:
  1. [`tools/daily_briefing.py`](tools/daily_briefing.py): `_call_deepseek_briefing()` の試行モデル順を `("deepseek-chat", "deepseek-flash")` から `("deepseek-flash", "deepseek-chat")` へ変更。
- **根拠・検証**:
  - 2026-12-14 の DeepSeek-V4.1-Flash-1214 公開（公式API `deepseek-flash` は自動切替・料金据え置き）に伴い、メイン処理（`main8.py` / `weekly_review.py`）と同様にフォールバック時も `deepseek-flash` を優先するよう統一。
  - `uv run --no-project --python 3.11 python -m py_compile tools/daily_briefing.py` を通過確認。
- **影響・ロールバック**:
  - 通常時の Gemini 経路には影響なし。Gemini 失敗時の DeepSeek フォールバックで `deepseek-flash` が優先される（失敗時は従来通り `deepseek-chat` へフォールバック）。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py`, `CHANGELOG.md`

---

## 2026-12-15

### 中核ロジックの最小自動テスト（`tests/test_core_logic.py`・6件）を追加
- **commit**: この変更（最小自動テスト整備）
- **種別**: テスト / 品質基盤
- **変更**:
  1. **[`tests/test_core_logic.py`](tests/test_core_logic.py) を新設（標準 `unittest`・オフライン完結・6件）**:
     - `common/features.py`: v3スコア非線形減点（満点帯・+40%/+120%超減衰）、価格帯フィルター（1,200円境界・CLI引数上書き）、過熱度別エントリー判定（`low`/`moderate`/`strong`/`extreme`・25日線下限ガード）。
     - `tools/check_strategy_plan.py`: 保有OCO判定（損切・利確・同日両到達時の損切優先・最大保有日）、押し目到達判定・寄り付き前誤到達防止（`allow_trigger=False`）・同日損切・条件NGブロック、セクター10銘柄未満NGガード。
  2. **[`docs/PLAN.md`](docs/PLAN.md) / [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) / [`PROJECT_STATUS.md`](PROJECT_STATUS.md) を更新**:
     - テスト基準を「中核自動テスト 6件 PASS」へ更新し、完了フェーズを `PLAN_ARCHIVE.md` へ退避。次の1手を `2026-12-19` 以降のセクター色閾値検証へ切り替え。
- **根拠・検証**:
  - AI改修時の「別ロジック破壊・既知バグ再発」を数秒で検知するガードレールとして整備。
  - `uv run --offline --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v` を実行し、`Ran 6 tests in 0.002s / OK` を確認。
  - 既存の `main8.py`・`common/`・`tools/`・`docs/strategy_params.json` は未変更。
- **影響・ロールバック**:
  - 本番動作・出力JSONへの影響なし。戻す場合は該当コミットを `git revert`。
- **関連**: `tests/test_core_logic.py`, `docs/PLAN.md`, `docs/PLAN_ARCHIVE.md`, `PROJECT_STATUS.md`, `CHANGELOG.md`

---

## 2026-12-13

### ドキュメント3ファイル分離（AGENTS / PLAN / PLAN_ARCHIVE）と現行仕様書の整合整理
- **commit**: この変更（ドキュメント分離・スリム化）
- **種別**: ドキュメント / 運用整備
- **変更**:
  1. **[`AGENTS.md`](AGENTS.md) を不変ルール中心（31行）へスリム化**:
     - 「依頼範囲外の勝手なリファクタ禁止」「既存JSONスキーマ互換性維持」「変更後の最小構文チェック・テスト必須」「`PLAN.md`／`PLAN_ARCHIVE.md` 運用」を開発ガードレールとして明記（Antigravity 以外のAIツールでも有効化）。
     - データ同期・GitHub Actions 起動・作戦ノート／台帳更新などの詳細運用手順を **[`docs/OPS_COMMANDS.md`](docs/OPS_COMMANDS.md)** へ欠落なく分離。
  2. **[`docs/PLAN.md`](docs/PLAN.md) と [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) を新設**:
     - `docs/PLAN.md` に現在地（基準コミット・実験タグ・テスト基準）と次に進める1フェーズ（完了条件・触る範囲／触らない範囲）を1画面に集約。
     - `docs/PLAN_ARCHIVE.md` に「通常セッションでは読み込まないこと」を明記し、旧 `PROJECT_STATUS.md` の2026-11完了フェーズと §12（2026-10以前の変更履歴概要）を退避。
  3. **[`PROJECT_STATUS.md`](PROJECT_STATUS.md) と [`README.md`](README.md) の整合修正**:
     - `PROJECT_STATUS.md` 内の `PROMPT_VERSION` 表記を `2026-11-22-1` に統一し、Gemini Google Search Grounding が「検討中／PoC」と残っていた古い記述を現行稼働状態に合わせて整理。
     - `README.md` の旧 Phase 2 スコア表を現行 v3（5成分）へ更新し、`docs/PLAN.md`・`docs/OPS_COMMANDS.md` への導線を追加。
- **根拠・検証**:
  - 長期運用で `AGENTS.md`（165行）と `PROJECT_STATUS.md`（414行）が肥大化し、同一ファイル内に完了済み項目や新旧の仕様矛盾が生じていたため、不変ルール・次の1手・過去ログ倉庫・運用手順書へ役割を分離。
  - 既存コード・設定JSONは未変更。全更新ファイルの行数と相対Markdownリンクの実在を確認済み。
- **影響・ロールバック**:
  - コード・ワークフロー・出力JSONへの影響なし。戻す場合は該当コミットを `git revert`。
- **関連**: `AGENTS.md`, `docs/PLAN.md`, `docs/PLAN_ARCHIVE.md`, `docs/OPS_COMMANDS.md`, `PROJECT_STATUS.md`, `README.md`, `CHANGELOG.md`

---

## 2026-12-04

### 朝ブリーフィングの寄り付き前「買い到達」誤判定防止と、到達時の触れた高値/安値表示追加
- **commit**: この変更（朝の到達誤判定防止＋到達理由表示）
- **種別**: バグ修正 / 通知
- **変更**:
  1. **`tools/daily_briefing.py` の `collect_context()` 修正**:
     - `slot == "morning"`（東証寄り付き前）および価格データ日付が `plan.data_date` 以前の場合は `csp.evaluate_watch(..., allow_trigger=False)` を渡し、前日までの安値による「本日買い到達」誤表示・誤リマインドを防止。
     - `pos_evals` / `watch_evals` に `day_high` / `day_low` を追加。
  2. **`tools/daily_briefing.py` の `build_discord_embeds()` 表示改善**:
     - `triggered` / `triggered_then_stop` 表示時に、現在値の横に `(安値 ...)`（ブレイク時は `(高値 ...)`）を併記し、終値と入口価格が違って見える理由が一目で分かるようにした。
- **根拠・検証**:
  - 2026-12-04 06:16 JST の朝ブリーフィングで、寄り付き前にもかかわらず前日安値により全3銘柄が `[買い到達]`（本日到達）と表示され、かつ現在値（終値）との乖離理由が分からなかった事象への対応。
  - `python -m py_compile tools/daily_briefing.py` および `build_discord_embeds` の `(安値 588)` 出力テストを通過。
- **影響・ロールバック**:
  - 翌営業日以降の朝ブリーフィングから前日安値での誤到達がなくなり、日中・夜の到達時も触れた安値/高値が併記される。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py`

---

## 2026-12-03

### 自律ブリーフィングの台帳期限判定における型比較バグ（TypeError）を修正（この変更）
- **commit**: この変更（daily_briefing.py 日付比較修正）
- **種別**: バグ修正 / 通知
- **変更**:
  1. **`tools/daily_briefing.py` の `plan_expired` 判定修正**:
     - `collect_context()` 内で `datetime.date` 型の `today` と `str` 型の `plan_valid_until`（例：`"2026-12-12"`）を直接比較していた箇所を `today.isoformat() > plan_valid_until[:10]` へ修正。
- **根拠・検証**:
  - 2026-12-03 06:15 JST の朝ブリーフィング（run `46972423263`）で `TypeError: '>' not supported between instances of 'datetime.date' and 'str'` が発生したため修正。
  - `python -m py_compile tools/daily_briefing.py` および境界日単体検証（期限前・当日・期限切れ・空文字）を通過。
- **影響・ロールバック**:
  - 朝・昼・引け前・夜の全ブリーフィングが正常動作する。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py`

---

## 2026-12-03

### 1306.T取得失敗時のリスクオフ誤判定防止・夜AI/ブリーフィング二重実行ガード・入口到達の約定断定防止
- **commit**: この変更（地合いフォールバック＋夜AI重複防止＋到達表現修正）
- **種別**: バグ修正 / ワークフロー / AIプロンプト
- **変更**:
  1. **`main8.py` / `tools/check_strategy_plan.py` / `tools/daily_briefing.py` の地合い取得失敗フォールバック**:
     - `main8.py` で `fetch_market_regime()` が `None` を返した際、既存の `docs/history/meta.json` の `regime` を引き継ぐ（`stale_fallback: true`）よう修正し、`1306.T` の一時取得失敗で `regime` が空上書きされるのを防止。
     - `tools/check_strategy_plan.py` の `check_conditions()` で `regime` が空（`close` / `sma` が `None`）のときは強制リスクオフ誤判定を回避。
     - `tools/daily_briefing.py` で `yfinance` の `1306.T` 取得失敗時は `meta.json` の `regime.close` へフォールバックするよう修正。
  2. **`.github/workflows/daily_main8_ai.yml` の `schedule` 二重実行防止ガード**:
     - `weekly_review.yml` と同様に、`schedule` 起動時のみ `docs/recommendations.json` の `date` が当日（JST）と一致していれば既にGAS経由で完了済みとみなして全ステップをスキップするガードを追加。
  3. **`tools/daily_briefing.py` の「到達＝約定断定」防止**:
     - `positions` が空（保有ゼロ）で `watchlist` が `triggered` になっただけのときは「入口に到達（指値を出していれば約定確認・未発注なら押し目確認）」と表現し、勝手に約定済みと断定しないようプロンプトへ明記。
- **根拠・検証**:
  - 2026-12-03 の夜ブリーフィングが17:21と20:22以降で二重配信され、20:22回では `1306.T` 取得失敗により全監視銘柄が `blocked_waiting`（リスクオフ誤判定）となった事象への対策。
  - `python -m py_compile main8.py tools/check_strategy_plan.py tools/daily_briefing.py` および `check_conditions` の単体検証（空 `regime` → 誤ブロック回避、実 `risk_on=False` → 正常ブロック）を通過。
- **影響・ロールバック**:
  - 夜AI推奨・夜ブリーフィングはGAS定刻起動の1回（GAS未達時のみ `schedule` がフォールバック）に整理され、一時的なYahoo Finance取得失敗によるリスクオフ誤報が再発しなくなる。戻す場合は該当コミットを `git revert`。
- **関連**: `main8.py` / `tools/check_strategy_plan.py` / `tools/daily_briefing.py` / `.github/workflows/daily_main8_ai.yml`

## 2026-12-02

### AI推奨の100株口座適合枠（1,200円以下）統一と、作戦トリガーの当日安値誤発火バグ修正
- **commit**: この変更（AI推奨・作戦台帳の前提統一＋トリガー誤発火修正）
- **種別**: 仕様変更 / バグ修正 / ドキュメント
- **変更**:
  1. **`docs/strategy_params.json` の口座ルール統一**:
     - `portfolio` に `min_lot: 100`・`odd_lot_allowed: false`・`max_position_pct: 20` を追加し、作戦台帳の100株＋OCO運用と前提を一致させた。
     - `price_filter.max_price` を `3000` から **`1200`**（参考資金60万円×20%＝12万円÷100株）へ変更し、AI第2母集団がそのまま作戦台帳へ採用できる口座適合候補を順位付けするようにした。
  2. **`main8.py` の100株単位計算と通知ラベル改善**:
     - `build_recommendations()` で資金上限（`max_position_pct`）と単元株制約（`odd_lot_allowed=false` 時は `min_lot` 刻み切り捨て）を反映。
     - Discord通知で `suggested_qty == 0` の銘柄は単元未満の株数（例：4株・42株）ではなく `100株枠外（参考）` と表示し、レンジ見出しを `¥1,200以下（100株口座枠）` と明示した。
  3. **`tools/check_strategy_plan.py` の当日安値誤発火バグ修正**:
     - 引け後に作成した作戦台帳（`data_date` 当日）に対して、作成前の当日日中安値で `triggered`（買い入口到達）と誤判定していた不具合を修正。`px_date <= plan.data_date` の場合は新規到達判定をスキップ（`allow_trigger=False`）するようにした。
- **根拠・検証**:
  - 2026-12-02のAI推奨（1株単位・3,000円未満）と作戦台帳（100株・1,200円以下）の不一致、および17:03の作戦トリガー誤通知を再現・特定して修正。
  - `python -m py_compile main8.py tools/check_strategy_plan.py`、`docs/strategy_params.json` のJSON検証、`evaluate_watch` の当日／翌日単体検証（`same_day: waiting` / `next_day: triggered`）、`python tools/check_strategy_plan.py --mode eod --force` による `status.json` 正常化を通過。
- **影響・ロールバック**:
  - 次回のAI推奨実行（`daily_main8_ai.yml` / `refresh_data_ai.yml`）から1,200円以下の口座適合枠でAI推奨が生成され、作戦台帳と候補が一致する。戻す場合は該当コミットを `git revert`。
- **関連**: `docs/strategy_params.json` / `main8.py` / `tools/check_strategy_plan.py` / `docs/strategy/status.json` / `PROJECT_STATUS.md` / `docs/guide.html`

### ブリーフィング「悪魔の代弁者」の拒否権バイアス緩和・最新地合い優先化、および作戦ノート・台帳更新（再開初戦モード）
- **commit**: この変更（ブリーフィング改善＋作戦ノート `2026-12-02-1612`）
- **種別**: AIプロンプト / 通知 / 作戦更新
- **変更**:
  1. **`tools/daily_briefing.py` の改善**:
     - 内部合議の「③悪魔の代弁者」から「（拒否権）」を外し、無条件にエントリーを止めるのではなく「入る・持ち続ける場合の最大の失敗シナリオと撤退条件（損切りライン・崩れのサイン）」を1つ指摘する役割へ変更（見出しも `**⚠️ 悪魔の代弁者（撤退条件・注意点）**` へ調整）。
     - `data_dates` に `plan_valid_until` と `plan_expired` を追加し、プロンプトのルール7で「地合い数値は常に `market` の最新値を正とし、台帳の `rules` 内に書かれた過去の数値と矛盾する場合は `market` を優先する（`plan_expired` が true なら台帳更新の検討を添える）」と明記。
  2. **作戦ノート・作戦台帳の更新（`2026-12-02-1612`）**:
     - 2026-12-02確定終値（1306.T 411.9円・200日線比+1.83%・3日連続上回り、全2,908銘柄の25日線上比率44.2%、5日平均+2.82%）で再開4条件を満たしたため、11/23台帳の新規停止を解除し「再開初戦モード（同時保有1銘柄・100株・投資額12万円以下・1取引リスク2,500円以内）」へ移行。
     - 監視候補に東京海上ホールディングス（8766）・ヤマダホールディングス（9831）・ＬＩＮＥヤフー（4689）を登録し、旧台帳を `docs/strategy/plans/2026-11-23-1138.json` へ退避。
- **根拠・検証**:
  - 2026-12-02朝のDiscordブリーフィングで、古い台帳（11/23作成・期限11/28）の数値（25日線上19.1%）と「悪魔の代弁者（拒否権）」が重なり過剰にエントリーを抑止していた事象への対応。
  - `python -m py_compile tools/daily_briefing.py`、`python tools/check_strategy_plan.py --mode eod --force`、全JSON構文検証、`python tools/plan_staleness.py --json`（`FRESH`）を通過。
- **影響・ロールバック**:
  - 次回以降のDiscordブリーフィングから新しい役割と最新台帳が反映される。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py` / `docs/strategy/active.json` / `docs/strategy/status.json` / `docs/strategy/events.json` / `docs/strategy/plans/2026-11-23-1138.json` / `docs/weekend/2026-12-02-1612.json` / `docs/weekend/index.json`

---

## 2026-11-28

### 週次答え合わせのpush失敗・SCORE_VERSION未定義修正と schedule フォールバック化（この変更）
- **commit**: この変更（週次レビュー修正・フォールバック化）
- **種別**: バグ修正 / ワークフロー
- **変更**:
  1. **`.github/workflows/weekly_review.yml` のコミット対象拡張とフォールバック化**:
     - `git add` 対象に `docs/ai_analysis` を追加し、4人合議制 Grounding のキャッシュ更新（`{date}_grounding.json`）が未ステージのまま残って `git pull --rebase` が exit code 128 で失敗する不具合を解消（`--autostash` も付与）。
     - `concurrency: { group: weekly-review, cancel-in-progress: false }` を追加して GAS（`workflow_dispatch`）と `schedule` の同時実行競合を防止。
     - `schedule` 起動時のみ `docs/history/dates.json` 先頭日から期待週・期待基準日を算出し、`docs/weekly/latest.json` と `docs/weekly/plan.json` が既に完了済みなら全ステップをスキップするガードを追加（GAS が動作しなかった場合のみ動くフォールバックとして機能）。
  2. **`back_tester/weekly_review.py` の `SCORE_VERSION` インポート漏れ修正**:
     - `common.version` から `SCORE_VERSION` をインポートするよう修正し、`build_next_week_plan()` で `name 'SCORE_VERSION' is not defined` により来週の作戦（`docs/weekly/plan.json`）生成が失敗していた不具合を解消。
- **根拠・検証**:
  - 2026-11-28 09:01 JST の GAS 起動（run `46085598888`）の失敗ログから両原因を特定。
  - `python -m py_compile back_tester/weekly_review.py`、`common.version` からのインポート確認、フォールバック判定ロジックのローカル検証を通過。
- **影響・ロールバック**:
  - 週次答え合わせと来週の作戦（`plan.json`）が正常に更新・push され、土曜の `schedule` は GAS 完了済みなら二重実行せずスキップされる。戻す場合は該当コミットを `git revert`。
- **関連**: `.github/workflows/weekly_review.yml` / `back_tester/weekly_review.py`

---

## 2026-11-22

### DiscordブリーフィングのEmbedカード化・750文字短縮、「今日の作戦」「作戦ノート」画面の視認性大幅改善（この変更）
- **commit**: この変更（ブリーフィング＆作戦画面UI改善）
- **種別**: 通知 / UI / ドキュメント
- **変更**:
  1. **`tools/daily_briefing.py` の Embed カード化と簡潔出力**:
     - `generate_ai_briefing()` のプロンプトを5ブロック（`**🎯 結論**`・`**📰 地合い・材料**`・`**📊 保有・監視の動き**`・`**⚠️ 悪魔の代弁者（注意点）**`・`**👉 次の行動**`）合計750文字以内に圧縮し、Gemini 応答時の `usageMetadata`（`prompt` / `output` / `thoughts` / `total` トークンと検索クエリ数）を標準出力へ記録するよう追加。
     - `build_discord_embeds()` と `send_discord_payload()` を新設し、緊急度・地合いに応じた左端カラーバー、2列整列の地合い・保有/監視フィールド、Markdownリンク、フッターメタ付きの Discord Embed 送信（失敗時テキストフォールバック）を実装。
  2. **`docs/strategy.html`（「今日の作戦」）のスマホ向け一新**:
     - 説明文・DDチェック・見直し予定をヘッダー内の折りたたみ（`<details>`）へ格納し、最上部に状況別の結論ステータスバナー（緊急赤・到達緑・リスクオフ橙・通常青＋台帳日付ズレ警告ピル）を追加。
     - 「今日やること」を銘柄ごとのビジュアルカード（`銘柄名（コード）`、3列数値グリッド、損切〜利確の価格ゲージバー＋両端距離%）へ刷新。旧9列テーブル・見送り・ルール・履歴は件数バッジ付きの `<details>` 折りたたみへ整理し、日時表記を `M/D HH:mm` に短縮。
  3. **`docs/weekend.html`（「作戦ノート」）のアコーディオン化**:
     - 各セクションを `<details>` 化し、最重要4セクション（`summary` / `positions` / `plan` / `candidates`）のみ初期展開。「すべて開く／要点のみに戻す」ボタン追加、目次クリック時の自動展開＆スクロール、日時表記短縮・行間調整を実施。
- **根拠・検証**:
  - スマホ画面での文字過密・横スクロール・長文スクロールによる視認性低下を解消するため。
  - `python -m py_compile tools/daily_briefing.py`、オフライン `--dry-run` による Embed 構築検証、および HTML 内 `<script>` 構文チェックを実行して通過を確認。
- **影響・ロールバック**:
  - 売買ロジックやデータ生成仕様は不変。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py` / `docs/strategy.html` / `docs/weekend.html` / `PROJECT_STATUS.md`

### Gemini Google Search Grounding を「4人の株専門家による合議制（材料精査・需給・悪魔の代弁者・委員長）」へ拡張（この変更）
- **commit**: この変更（4人合議制 Grounding プロンプト実装）
- **種別**: AI連携 / スクリーナー / 週次レビュー / 自律ブリーフィング / ドキュメント
- **変更**:
  1. **`main8.py` Stage 2.5 の4人合議制プロンプト化**:
     - `ground_candidates_with_gemini()` の入力に各銘柄の株価・25日乖離・RSI14・5日騰落率・過熱度を追加し、Google検索で得たニュースの中身と織り込み度を突き合わせられるように改善。
     - システムプロンプトを「①材料・ファンダ精査官（`catalyst_quality`）②需給・織り込み判定官（`priced_in_risk`）③悪魔の代弁者・リスク審査官（`veto`）④投資委員長（`committee_verdict`: `approve_strong`/`approve`/`hold_watch`/`reject`）」の4人合議プロセスに刷新。
     - `apply_grounding_filter()` をバランス型に更新し、決算7暦日以内・`veto`/`reject`・`priced_in`（材料出尽くし警戒）は `recommend` → `watch` へ機械格下げする一方、記事が少ないだけの `weak/none` は「材料確認薄・テクニカル主導」と注記して残す。
     - `build_recommendations()` と `send_recommendations_to_discord()` に合議結果（`committee_verdict` / `catalyst_quality` / `priced_in_risk` / `committee_notes`）および Discord の攻め/反証1行サマリを追加。
  2. **`back_tester/weekly_review.py` への合議結果統合**:
     - `build_next_week_plan()` と `_plan_candidate_lines()` で `投資委員会:` / `攻め根拠:` / `反証懸念:` を候補行に注入し、`_plan_system_prompt()` で `approve_strong`/`approve` 優先、`reject`/`priced_in` を `avoid` へ回すよう指示。
  3. **`tools/daily_briefing.py` の4人合議プロセス統一**:
     - `generate_ai_briefing()` のシステムプロンプトに同じ4人合議（材料精査・需給5分足・悪魔の代弁者による反証・委員長の最終結論）を組み込み、出力見出しを『■ 結論（委員長）』『■ 地合い・材料精査』『■ 監視・保有の判定（需給）』『■ 悪魔の代弁者（反証・注意点）』『■ 次の行動』へ統一。
  4. **コスト抑制ガードと版管理の更新**:
     - Gemini 3 系の思考トークン消費を抑えるため、`main8.py`（`_call_gemini_grounding` Step 1/2）と `tools/daily_briefing.py`（`generate_ai_briefing`）の `generationConfig` に `thinkingConfig: {"thinkingLevel": "low"}` を明示。
     - `common/version.py` の `PROMPT_VERSION` を `"2026-11-22-1"` に更新。
- **根拠・検証**:
  - `docs/ai_playbook.json`（直近12週・633件）で `avoid` の防衛効果は確認された一方、`recommend` と `watch` の差が出ていない課題に対し、ニュースの中身・織り込み度・反証（悪魔の代弁者）を明示的に分離して合議させる設計へ強化。
  - `py_compile` およびユニットテスト（4人合議 JSON 出力正規化、`reject` / `priced_in` 格下げと `weak` 注記保持、`build_recommendations` / Discord 出力、`weekly_review` 候補行、`daily_briefing` プロンプト）を実行して通過を確認。
- **影響・ロールバック**:
  - Google AI Studio の Paid Tier チャージ完了により `429` 回避の上で動作する想定。万が一制限時は現行通り DeepSeek へ安全にフォールバックする。戻す場合は該当コミットを `git revert`。
- **関連**: `main8.py` / `back_tester/weekly_review.py` / `tools/daily_briefing.py` / `common/version.py` / `PROJECT_STATUS.md` / `back_tester/README.md`

---

## 2026-11-18

### 豊田合成（7282）の約定反映とチャット約定報告の台帳即時反映ルールを追加（この変更）
- **commit**: この変更（約定反映・ブリーフィング連携ルール追加）
- **種別**: 作戦台帳 / 運用自動化 / ドキュメント
- **変更**:
  1. **`docs/strategy/active.json` の更新（豊田合成（7282）保有反映）**:
     - 本日（2026-11-18）の買付約定（基準価格 `1,030` 円）を受け、`watchlist` から `positions` へ移動（公開ルールに従い数量・口座区分・損益額は非記載、`stop: 985`, `take_profit: 1165`, `max_hold_until: "2027-01-19"`）。
     - 本日引け後の市場データ（`1306.T: 401.9` / 200日線 `403.0` 割れリスクオフ、全銘柄25日線上 `29.8%`、輸送用機器 `23.6%` 赤）を反映し、同時保有1銘柄上限のため新規監視を空（`[]`）に更新。
  2. **`AGENTS.md` と `tools/daily_briefing.py` の改善**:
     - `AGENTS.md` §6 に、チャットやスクリーンショットで約定・決済報告を受けた際の即時台帳更新（`active.json` → `check_strategy_plan.py` → `commit & push`）ルールを明文化。
     - `tools/daily_briefing.py` の `evaluate_csv_reminder()` で、すでに `positions` へ登録済みの銘柄に対して古い `triggered` 警告が出ないよう除外し、CSV未同期の手動反映保有がある旨を朝・夜に案内するよう調整。
- **根拠・検証**:
  - `python -m py_compile tools/daily_briefing.py` で構文確認。
  - `python tools/check_strategy_plan.py --mode eod --force`（`uv run`・`2026-11-18` 確定終値フォールバック）で `status.json` が `7282 豊田合成：保有継続` に更新されることを確認。
  - `daily_briefing.evaluate_csv_reminder()` を実台帳で呼び出し、手動反映済み保有（`7282`）の同期推奨メッセージが出力され、`triggered` 重複警告が出ないことを確認。
- **影響・ロールバック**:
  - 今夜 20:15 以降の自動ブリーフィングおよび日中チェックが、豊田合成（7282）の保有OCO監視（損切985 / 利確1,165）に切り替わる。
- **関連**: `docs/strategy/active.json` / `docs/strategy/status.json` / `docs/strategy/events.json` / `tools/daily_briefing.py` / `AGENTS.md`

---

## 2026-11-18

### DiscordブリーフィングのGemini失敗時にDeepSeekへフォールバックするよう改修（この変更）
- **commit**: この変更（daily_briefing DeepSeek フォールバック）
- **種別**: AI連携 / ワークフロー / 通知
- **変更**:
  1. `tools/daily_briefing.py`: `_call_deepseek_briefing()` を追加し、`generate_ai_briefing()` で Gemini（`gemini-3-flash-preview` / `gemini-3.1-pro-preview`）が未設定・429・エラー等で失敗した場合に `DEEPSEEK_API_KEY`（`deepseek-chat` → `deepseek-flash`）へフォールバックして AI 要約を生成するよう改修（Web検索ツールなしのため入力JSONの事実のみで要約する注記を付与）。
  2. `.github/workflows/daily_briefing.yml` / `.github/workflows/daily_main8_ai.yml`: `DEEPSEEK_API_KEY: ${{ secrets.DEEPSEEK_API_KEY }}` をブリーフィング実行ステップの環境変数に追加。
- **根拠・検証**:
  - 2026-11-17 夜の `daily_briefing.yml` テスト実行にて `gemini-3.1-pro-preview HTTP 429`（Paid Tier 未設定）により定量サマリへフォールバックしたため、追加課金設定なしで既存の DeepSeek 枠へ繋ぐ暫定フォールバックを実装。
  - `python -m py_compile tools/daily_briefing.py` およびモックテスト（`GEMINI_API_KEY=''` で `deepseek-chat (fallback)` が返ること）をローカルで検証。
- **影響・ロールバック**:
  - Gemini 側が 429 等で落ちても DeepSeek が使えれば AI 要約が生成される（判定欄に `deepseek-chat (fallback)` と表示）。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py` / `.github/workflows/daily_briefing.yml`

---

## 2026-11-17

### 自律調査＆Discordブリーフィング（朝・昼・引け前・夜）と GAS 定刻起動・CSV更新催促を実装（この変更）
- **commit**: この変更（自律ブリーフィング＋GAS定刻起動）
- **種別**: 運用自動化 / ワークフロー / AI連携 / バグ修正 / ドキュメント
- **変更**:
  1. **`tools/daily_briefing.py` と `.github/workflows/daily_briefing.yml` を新規作成**:
     - `morning` / `midday` / `preclose` / `evening` の4スロットに対応し、東証営業日（`pandas_market_calendars` の `XTKS`）のみ動作（`--force` で強制可）。
     - リアルタイム指数（`1306.T`・`^N225`・`JPY=X`）・監視/保有銘柄・同業種比較銘柄を取得し、`midday` / `preclose` では5分足から「下落継続（落ちるナイフ警戒）／下げ止まり・横ばい／反発基調」を定量判定。
     - `evaluate_csv_reminder()` により、直近の到達/決済イベント、引け前の買い条件達成見込み、台帳基準日の遅れ、または最終取引日からの日数経過を検知して「取引履歴CSVのダウンロード＆`/strategy-note` 実行」の催促文面を自動付与。
     - `GEMINI_API_KEY`＋`google_search` Grounding で状況判断を生成し `DISCORD_WEBHOOK_URL` へ分割送信（API未設定・制限時は定量サマリへフォールバック）。
  2. **既存ワークフロー連携と競合防止**:
     - `.github/workflows/daily_main8.yml` と `daily_main8_ai.yml` に `concurrency`（`main8-screener-data`）を追加し、GAS起動と既存cronの重複時でも競合しないよう調整。
     - `daily_main8_ai.yml` の最終ステップに `python tools/daily_briefing.py --slot evening`（`continue-on-error: true`）を追加。
  3. **GAS定刻起動スクリプト（`tools/gas/trigger_workflows.gs`・`tools/gas/README.md`）を作成**:
     - Google カレンダーの日本の祝日＋年末年始を判定し、営業日の 06:15 / 12:15 / 14:50 / 16:00 / 20:15（土曜は 09:00）にピンポイントのワンショットトリガーを自動予約する仕組みを実装。
  4. **`tools/check_strategy_plan.py` の単一銘柄 MultiIndex バグ修正**:
     - `fetch_prices()` で単一銘柄（1件のみ監視時）に `yfinance` が MultiIndex カラムを返して `KeyError: ['Close']` になっていた不具合を修正。
- **根拠・検証**:
  - `python -m py_compile tools/check_strategy_plan.py tools/daily_briefing.py` で構文確認。
  - `uv run --no-project --python 3.11 --with yfinance --with pandas_market_calendars python tools/check_strategy_plan.py --mode intraday --dry-run --force` で `7282 豊田合成` のライブ価格読込成功を確認。
  - `uv run ... python tools/daily_briefing.py --slot preclose --dry-run` で 5分足判定（「下げ止まり・横ばい圏」）と CSV催促文面の生成を確認。
- **影響・ロールバック**:
  - 既存の日次スクリーニングやスコア計算ロジックは不変。GASを設定しない場合は `daily_main8_ai.yml` 完了後の `evening` ブリーフィングのみ自動追加され、`daily_briefing.yml` は手動/GAS起動時のみ動く。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py` / `tools/check_strategy_plan.py` / `.github/workflows/daily_briefing.yml` / `.github/workflows/daily_main8.yml` / `.github/workflows/daily_main8_ai.yml` / `tools/gas/trigger_workflows.gs` / `tools/gas/README.md` / `PROJECT_STATUS.md` / `docs/ops.html` / `AGENTS.md`

---

## 2026-11-17

### DiscordブリーフィングおよびGemini Groundingの旧Geminiモデル指定（2.0/2.5系）を3系へ更新（この変更）
- **commit**: この変更（Geminiモデル指定の更新）
- **種別**: AI連携 / 通知 / ドキュメント
- **変更**:
  1. `tools/daily_briefing.py`: `_generate_ai_briefing()` の `models` を `["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-pro"]` から `["gemini-3-flash-preview", "gemini-3.1-pro-preview"]` へ更新。
  2. `main8.py`: `_call_gemini_grounding()` の既定モデル・フォールバック一覧（`gemini-2.5-flash` / `gemini-2.0-flash` / `gemini-2.5-pro`）を `gemini-3-flash-preview` / `gemini-3.1-pro-preview` へ更新。
  3. `docs/strategy_params.json`: `ai.grounding_model` を `"gemini-2.5-flash"` から `"gemini-3-flash-preview"` へ更新。
  4. `PROJECT_STATUS.md`: Grounding 仕様記述の既定モデル名を同期。
- **根拠・検証**:
  - 2026-11-17 の朝・夜 Discord ブリーフィングで `gemini-2.5-pro HTTP 404`（`no longer available to new users. Please update your code to use models/gemini-3.1-pro-preview`）により AI 要約がスキップされたため。
  - `python -m py_compile tools/daily_briefing.py main8.py` および `docs/strategy_params.json` の JSON 読込で構文・形式を確認（実API疎通は GitHub Actions 実行時に確認）。
- **影響・ロールバック**:
  - `daily_briefing.yml` および `main8.py` の Stage 2.5 Grounding が Gemini 3系を使用するようになる。戻す場合は該当コミットを `git revert`。
- **関連**: `tools/daily_briefing.py` / `main8.py` / `docs/strategy_params.json` / `PROJECT_STATUS.md`

---

## 2026-11-16

### Gemini Google Search Grounding（リアルタイムWeb検索）による上位候補の決算日・IR・悪材料の自動裏取りを実装（この変更）
- **commit**: この変更（Gemini Google Search Grounding 実装）
- **種別**: AI連携 / スクリーナー / 週次レビュー / ドキュメント
- **変更**:
  1. **`main8.py` に Stage 2.5（Gemini Google Search Grounding）を追加**:
     - `_call_gemini_grounding()`: `tools: [{"google_search": {}}]` を用いてリアルタイムWeb検索を実行。JSONが直接抽出できない場合のみ検索ツールなしでJSON構造化する二段構成を採用し、429クォータ超過・通信失敗時は安全にスキップする。
     - `ground_candidates_with_gemini()`: 一次選別（DeepSeek）の上位候補（最大 `ai.grounding_max_stocks=10` 件）について、株探・TDnet・企業IR等から「次回決算発表予定日」「直近決算・IR要点」「致命的悪材料」を調査し、`docs/ai_analysis/{date}_grounding.json` にキャッシュ保存。
     - `apply_grounding_filter()`: yfinance で欠損していた決算日を `results`（および `docs/earnings.json`）へ補完し、基準日から `ai.earnings_block_days`（既定 `7` 暦日≒5営業日）以内に決算がある銘柄および致命的悪材料（`has_fatal_risk=True`）のある銘柄を機械的に `recommend` → `watch` へ格下げ。
  2. **`back_tester/weekly_review.py` への統合**:
     - `build_next_week_plan()` で `ground_candidates_with_gemini()` を呼び出し（同日キャッシュ再利用）、`決算:` / `Web確認IR:` / `Web懸念:` を候補行に注入。`_plan_system_prompt()` にも決算接近・悪材料銘柄を `avoid` へ回す指示を追加。
  3. **設定・版管理の更新**:
     - `docs/strategy_params.json` の `ai` セクションに `grounding_enabled: true`, `grounding_model: "gemini-2.5-flash"`, `grounding_max_stocks: 10`, `earnings_block_days: 7` を追加。
     - `common/version.py` の `PROMPT_VERSION` を `"2026-11-16-1"` に更新。
- **根拠・検証**:
  - 2026-11-16 に東京海上ホールディングス（8766）の yfinance 決算日が `null` のまま 11/19（木）中間決算が迫っていた事例を受け、一次選別後の少数精鋭のみ Web 検索で決算日・悪材料を機械的に裏取りするハイブリッド設計を採用。
  - `py_compile` とモックテスト（`_call_gemini_grounding` の二段JSON構造化、`apply_grounding_filter` による決算接近・悪材料の `recommend` → `watch` 格下げ、決算日補完、`weekly_review` のキャッシュ・プロンプト注入）をローカルで検証。
- **影響・ロールバック**:
  - `GEMINI_API_KEY` 未設定や無料枠429時は現行 DeepSeek 判定のままフォールバックし、日次バッチが止まることはない。無効化する場合は `strategy_params.json` の `ai.grounding_enabled` を `false` に変更するか `git revert`。
- **関連**: `main8.py` / `back_tester/weekly_review.py` / `docs/strategy_params.json` / `common/version.py` / `PROJECT_STATUS.md` / `back_tester/README.md`

---

## 2026-11-15

### 履歴差分・リスク上限・週次作戦キャッシュ/通知の不具合修正、過熱度lowエントリー指針と3,000円以下候補の統合、日中60分cronの整理（この変更）
- **commit**: この変更（2026-11-15 現状分析・改善計画の実装）
- **種別**: スクリーナー / 週次レビュー / AIプロンプト / ワークフロー / ドキュメント
- **変更**:
  1. **`main8.py` `_diff_counts()` の gzip 対応**: `docs/history/{date}.json.gz`（および `latest.json.gz`）を優先して読み込み、平文 `.json` にフォールバックする `_read_history_file()` を追加。履歴 gzip 化以降、毎回 `added = 全銘柄, updated = 0` となり「株価データ変更なし」判定が効かなくなっていた不具合を修正。
  2. **`main8.py` 推奨株数の1トレード最大許容損失額キャップ**: `build_recommendations()` で `portfolio.max_risk_per_trade_jpy`（現行 `5000` 円）を読み取り、`min(reference_capital_jpy * risk_per_trade_pct / 100, max_risk_per_trade_jpy)` をリスク予算として `suggested_qty` を算出。`portfolio_guide` にも `max_risk_per_trade_jpy` を出力。
  3. **`weekly_review.py` 来週の作戦キャッシュ・候補・Discord通知の改善**:
     - `build_next_week_plan()` のキャッシュ再利用条件に `score_version == SCORE_VERSION` と `prompt_version == PROMPT_VERSION` を追加し、`--force-plan` オプション（`weekly_review.yml` の `workflow_dispatch` 入力含む）を新設。
     - `_load_latest_candidates()` に `recommendations.json` の `picks_in_range`（3,000円以下レンジ推奨）を統合し、`_plan_system_prompt()` で標準口座（60万円・100株単位）で実行可能な3,000円以下銘柄を `top_pick` または `backups` に必ず含めるよう明記。
     - `notify_weekly_result()` が存在しない `headline`/`summary` ではなく `plan.json` の実キー（`top_pick` / `market_view`）を参照し、週次Discord通知に来週の本命（`銘柄名（コード）`）と総括を出力するよう修正。
     - `.github/workflows/weekly_review.yml` のキャッシュキーを `github.run_id` から `hashFiles('docs/history/dates.json')` に変更。
  4. **AIプロンプトの過熱度別エントリー指針の精緻化（`PROMPT_VERSION = 2026-11-15-1`）**:
     - ウォークフォワード検証（2026-11-14）の `entry_style_comparison` 結果（`overheat_level == low` では成行 PF 1.43 > 押し目指値 PF 1.36、`moderate` では押し目指値 PF 1.53 > 成行 1.02、`high` では押し目指値 PF 2.50 > 成行 0.90）に基づき、`overheat_level == low` かつルール推奨入口が `breakout_chase` の銘柄を反射的に深い `pullback_wait` にしないよう `_ai_system_prompt()` と `_plan_system_prompt()` を更新。
  5. **作戦トリガー監視（`plan_check_intraday.yml`）の11月中旬効果測定と定期実行停止（案C）**:
     - `docs/strategy/events.json` の実績（2026-10-25以降の日中イベント発火0件、GitHub Actions 遅延中央値約100分・発火率約6割）を確認し、`PROJECT_STATUS.md` の計画（案C）通り平日60分間隔の `schedule` を停止し `workflow_dispatch`（手動実行）のみに変更。自動トリガー監視は引け後EOD（17:17 / 20:17 JST）と証券会社のOCO注文に集約。
  6. **作戦ノート `2026-11-15-2348` と作戦台帳の更新（11/16決算日反映）**: 2026-11-13の確定終値（1306.T 415.5・200日線比+3.23%、25日線上比率41.9%、5日平均+4.92%）と保有ゼロに基づき、東京海上ホールディングス（8766）は11/19（木）中間決算発表のため決算5日前ルールで見送り（`avoid`）とし、10/29に好決算（営業利益+16.1%）を通過済みの豊田合成（7282）の1,035円押し目（損切985・利確1,185・100株リスク5,000円・R/R 3.0）を唯一の優先度Aとして監視台帳に登録（同時保有上限1銘柄）。
  7. **ドキュメント同期**: `PROJECT_STATUS.md`、`docs/ops.html`、`docs/strategy.html`、`AGENTS.md`、`back_tester/README.md` を現行仕様に合わせて更新。
- **根拠・検証**:
  - 2026-11-14 ウォークフォワード OOS（15フォールド）: スコア分位スプレッド +0.391% / Spearman +0.919、株価帯別 OOS は `low`（500〜1,000円）PF 2.25・期待値 +4.26%・年率 +26.92%（40日保有）、`mid_low`（1,000〜2,000円）PF 2.22・期待値 +5.44%・年率 +28.43%（40日保有）。
  - 2026-W46 週次答え合わせ: AI推奨の見送り14件の成行追随仮想リターン平均 +3.62%（勝率78.6%）と、過熱度 `low` での過度な `pullback_wait` による取り逃がしを確認。
  - `py_compile` による構文チェック、`_diff_counts`（`2026-11-13.json.gz` 読込で `added=0, updated=0` となること）、`build_recommendations`（`max_risk_per_trade_jpy` キャップ動作）、`weekly_review.py`（`_load_latest_candidates` の `picks_in_range` 統合・`--force-plan`・Discord通知文面生成）をローカル検証。
- **影響・ロールバック**:
  - スコア計算式（`SCORE_VERSION = v3-research_upside-2026-10-18`）やセクター色閾値は不変。AIプロンプト版が `2026-11-15-1` に進み、次回のAI分析・週次作戦から反映される。
  - 戻す場合は該当コミットを `git revert`。
- **関連**: `common/version.py` / `main8.py` / `back_tester/weekly_review.py` / `.github/workflows/weekly_review.yml` / `.github/workflows/plan_check_intraday.yml` / `PROJECT_STATUS.md` / `docs/ops.html` / `docs/strategy.html` / `AGENTS.md` / `back_tester/README.md`

---

## 2026-11-07

### AGENTS.md の共通ルールをグローバル設定（`~/.config/opencode/AGENTS.md`）へ移動（この変更）
- **commit**: この変更（AGENTS.md 整理）
- **種別**: ドキュメント / 運用
- **変更**:
  - プロジェクトに依存しないルールを `AGENTS.md` から削除し、グローバル設定へ移動。対象は「結論を1〜3行」「用語の説明」「単位（率・金額）を分ける」「不確実性も伝える」「不安をあおらない」「行動レベルまで」「あいまいなら質問」の話し方、言語（コメント・コミットメッセージ・UI文言も日本語）、「トークンを出力・コミットしない」「個人情報を公開しない」「サンプルが少ないときは『まだ分からない』と言う」。
  - `AGENTS.md` §2 は金融固有のルール（銘柄名（コード）・資金/保有を先に聞く・投資助言の限界）だけに短縮し、見出しを「話し方（金融の前提）」へ変更。§5 の「トークンは出力しない」、§7 の「数字が少ないとき」「個人情報」の項も削除。
  - グローバル設定に「共通の仕事のルール」（進め方／話し方／文章の言語／安全・公開範囲）を追加。
- **根拠・検証**: 移動後の `AGENTS.md` を grep し、移動したルールが重複して残っていないことを確認（残るのは §6 の公開ページ固有の記述と §5 のトークン権限の説明のみ）。グローバル設定は48行。
- **影響・ロールバック**: このPCの全案件で共通ルールが効くようになる。一方、リポジトリだけを見る他者・他ハーネスには移動分が伝わらない（自分専用の前提）。戻す場合はグローバル設定の追記を削除し、この差分を `git revert`。
- **関連**: `AGENTS.md`、`~/.config/opencode/AGENTS.md`（リポジトリ外・未コミット）

---

## 2026-11-02

### 取引履歴の添付をルート保存する手順を追加し、作戦ノートを11/02版で更新（この変更）
- **commit**: この変更（取引履歴の添付運用）
- **種別**: ドキュメント / 運用
- **変更**:
  - `prompts/strategy_note.md` に「0-1. 取引履歴の添付があったら保存する」を追加。添付された `tradehistory(JP)_*.csv` は作業前にリポジトリ直下へ保存し、**読むだけでコミットしない**（`.gitignore` 済み・`git add` 前に `git diff --cached --name-only` で確認）。
  - `.opencode/command/strategy-note.md` の実行順にも同じ手順（0番）を追加。
  - 作戦ノート `docs/weekend/2026-11-02-0628.json` と台帳を更新。データ基準日 2026-10-30、取引履歴は2026-11-02版（最終約定 2026-10-29）。
  - 台帳の保有を三洋貿易（3176）に更新し、OCO 1,110 / 1,230 とサイズ半減の指示、新規は東京海上（8766）の550押し目1銘柄に変更。
- **根拠・検証**:
  - 11/02版CSV（32,530バイト・156行）をルートに保存し、`prepare_strategy_note.py` で保有1銘柄（3176）と10/28のエアトリ（6191）売却1,371（-6,200円）を確認。
  - `check_strategy_plan.py --mode eod --force` で状態を作り直し（3176「保有継続」・8766「買い入口550待ち」）。JSON検証済み、取引履歴はステージしていない。
- **影響・ロールバック**: 添付のたびにルートへCSVが増える（コミットはされない）。戻す場合はプロンプトの追記を `git revert`。
- **関連**: `prompts/strategy_note.md` / `.opencode/command/strategy-note.md` / `docs/weekend/2026-11-02-0628.json` / `docs/weekend/index.json` / `docs/strategy/active.json` / `docs/strategy/status.json` / `docs/strategy/events.json`

---

## 2026-10-24

### セクター色（業種の強さ）を追加し、赤はAI推奨から外す（この変更）
- **commit**: この変更（セクター色）
- **種別**: スコア/判定 / UI / ドキュメント
- **変更**:
  - `main8.py` に `sector_color_map()` / `apply_sector_filter()` を追加。**業種ごとに 緑（25日線上50%以上）/ 黄（30〜50%）/ 赤（30%未満）**を**全銘柄**（`excluded` を含む）で計算し、AIプロンプトにも「業種の色」を渡す。**AIが赤業種を recommend しても、機械的に watch へ格下げ**（理由を付与）。テクニカルだけで決め、ニュースは使わない。
  - `docs/sector_colors.json` を出力（日付・設定・業種ごとの n / 25日線上% / 色）。しきい値と `review_after` は `docs/strategy_params.json` の `sector_color`。
  - スクリーナー（`docs/index.html`）: 業種フィルタに 🟢🟡🔴、銘柄の業種に色ドット（ツールチップに25日線上%と銘柄数）。
  - 今日の作戦（`docs/strategy.html`）: 保有・監視の業種に色ドット、凡例、**見直し予定日の表示**。
  - `tools/check_strategy_plan.py`: 状態に `sector` / `sector_color` / `sector_above_sma25_pct` を追加。
  - **見直しの気づき**: `sector_color.review_after = 2026-12-19`。過ぎると `main8.py` が警告を出し、**週次Discordにも「見直し時期」**を追記。今日の作戦にも残り日数を表示。
  - `PROJECT_STATUS.md` / `docs/ops.html` にルールと見直し予定を記録。
  - `docs/strategy_params.json` の `portfolio` を台帳に合わせた（**max_positions 3 / max_per_sector 1 / risk 0.8% / 参考資金60万 / 1取引上限5,000円**）。スクリーナー上部の「推奨: 最大◯銘柄 / 1取引リスク◯%」も一致する。
- **根拠・検証**:
  - 直近6週（W38〜W43・90取引）の分解で、**銀行業 17件 -7.3%**、卸売業 19件 -6.8% と弱い業種に偏っていた。AI推奨にはセクター条件が効いていなかった。
  - 2026-10-23データでの分布（n≥10の30業種）: 緑5業種 / 黄11 / 赤14。銀行0%、情報・通信業54.9%、電気機器18.2%。
  - `sector_color_map` と `apply_sector_filter` のスモークテスト（赤業種の recommend が watch に落ち、理由が付くこと）を確認。
  - `check_strategy_plan.py` を実行し、保有・監視に業種色が付くことを確認。
- **影響・ロールバック**:
  - **赤業種の銘柄は「推奨」に出なくなります**（様子見には残る）。取引回数は減ります。
  - 閾値は暫定。**2026-12-19 までは変えない**（変えるなら `strategy_params.json` の `sector_color`）。
  - 戻す場合は `sector_color.enabled=false` で無効化、または `git revert`。
- **関連**: `main8.py` / `tools/check_strategy_plan.py` / `back_tester/weekly_review.py` / `docs/strategy_params.json` / `docs/sector_colors.json` / `docs/index.html` / `docs/strategy.html` / `docs/ops.html` / `PROJECT_STATUS.md`

### 3銘柄固定・DDブレーキ・保有期間40日の選択肢を追加（この変更）
- **commit**: この変更（DDブレーキとリスク上限）
- **種別**: 運用 / バックテスト / UI / ドキュメント
- **変更**:
  - `docs/strategy/active.json`: `policy.risk_per_trade_pct` を **1.0 → 0.8**、`max_risk_per_trade_jpy: 5000` を追加。`rules` に**DDブレーキ**を追加（「ピークから-10%で新規停止／-15%で全現金化（60万なら-6万/-9万）」「再開はピーク回復後、または2週間後に地合いが買いやすいへ戻ってから。再開時は半分のサイズ」「1取引のリスクは5,000円以内」。既存の「1万円以内」も5,000円に修正）。**銘柄数は3のまま**。
  - `docs/strategy.html`: ヘッダーに**DDチェックの1行**を追加（-10%で新規停止／-15%で全現金化／1取引のリスク上限）。
  - `back_tester/backtest_rolling_walkforward.py`: `TIER_EXIT_GRID` の `max_hold_days` に **40** を追加（7/14/20/40）。次回の月次で株価帯ごとに選ばせる。
  - `back_tester/weekly_review.py`: `compute_weekly_feedback` が **`plan.json`（来週の作戦）と `ledger.json` を週として読んでいた**のを修正し、週の重複も除去。これにより来週プランが直近N週の窓を1週分消費していた問題と、**W43が2回**出る問題を解消。
- **根拠・検証**:
  - 保有期間の比較（4,495取引・15フォールド・fixed）: 5日 **-2.5%/年**、10日 +9.0%、20日 +12.4%、**40日 +15.1%（DD52.6%）**、60日 +15.1%。週次はマイナスで、40日でほぼ頭打ち。
  - 同時保有数: 3銘柄 **-14.6%/年・DD62%**、4銘柄 -0.6%・56%、5銘柄 +8.9%・53%、8銘柄 +26.4%・43%。資金（60〜90万）を踏まえ**3銘柄固定**とし、代わりに**1取引リスクを5,000円へ引き下げ、DDブレーキを追加**。
  - DDの実額: 60万で-10%＝-6万、-15%＝-9万、-50%＝-30万。50%DDの回復には+100%必要。
  - フィードバック再計算（W38〜W43・90件）: baseline **-5.20%**、補正は low **-0.72** / moderate **+2.32**（W43が二重に数えられ、W38が窓から落ちていた状態を修正）。
- **影響・ロールバック**:
  - 新規の1取引リスク上限が**5,000円**になり、DD -10%で**新規停止**、-15%で**全現金化**。
  - 銘柄数は3のまま（変更なし）。40日は次回の月次で帯ごとに採用判断。
  - `docs/strategy_params.json` の `weekly_feedback` が再計算される（スコア補正がやや弱まる）。
  - 戻す場合は該当の変更を `git revert`。
- **関連**: `docs/strategy/active.json` / `docs/strategy.html` / `back_tester/backtest_rolling_walkforward.py` / `back_tester/weekly_review.py` / `docs/strategy_params.json` / `docs/weekly/feedback.json` / `PROJECT_STATUS.md`

### 保有期間の比較（5/10/20/40/60営業日）を月次バックテストに追加（この変更）
- **commit**: この変更（保有期間の検証）
- **種別**: バックテスト / 検証
- **変更**:
  - `back_tester/backtest_rolling_walkforward.py` に `HOLDING_PERIODS = [5, 10, 20, 40, 60]` と `holding_period_effect()` を追加。
  - **利確・損切・ATR倍率はそのまま**にし、`price_tiers[].max_hold_days` だけを 5/10/20/40/60 に差し替えて、同じウォークフォワードのテスト期間で成績を比べる（地合いフィルタは外して保有期間だけを比較）。
  - 出力に**件数・勝率・PF・期待値・年率・最大DD・最大負け**の表を追加（標準出力・結果JSONの `holding_period_effect`・Markdownレポート）。
- **根拠・検証**:
  - 「週次（5日）・月次（20日）・四半期（60日）のどれが良いか」を感覚ではなく数字で決めるため。直近の検証ではスコアv3の期待値が5日 +0.66% / 20日 +3.23% で、保有を伸ばす方が優位だった。
  - ダミー取引でのスモークテストで、`max_hold_days` の上書き・統計計算・**元の `params` を書き換えないこと**を確認。
- **影響・ロールバック**: 月次バックテストの実行時間が少し増える（5通り×フォールド）。**設定は自動で変わらない**（表を出すだけ。採用判断は手動）。戻す場合は追加関数と出力を `git revert`。
- **関連**: `back_tester/backtest_rolling_walkforward.py` / `.github/workflows/run_walkforward.yml` / `PROJECT_STATUS.md`

### 地合い・セクターの広がりを全銘柄で計算し、「リスクオン」の表示を平易化（この変更）
- **commit**: この変更（地合いの測り方と表示）
- **種別**: 判定 / UI / ドキュメント
- **変更**:
  - `tools/check_strategy_plan.py::breadth_for` と `tools/prepare_strategy_note.py::compute_breadth_and_sectors` で、**`excluded`（週足が13週線より下）の除外をやめ、全銘柄（価格>0）で広がりを計算**するようにした。n と `low_sample` を返し、**10銘柄未満は「参考外」**。`sector_ok` / `bank_sector_ok` は10銘柄未満を**条件NG**にする。
  - `docs/strategy.html`: 「リスクオン」→**「買いやすい」**、「リスクオフ」→**「慎重に」**。サブに `リスクオン・1306.T 420.6 ＞ 200日線 398.7（+5.4%）／割れたら新規停止` と**不等号・乖離・意味**を表示。各カードに**銘柄数**（10未満は「参考外」）を併記。
  - `docs/index.html`: ヘッダーのバッジを「地合い: 買いやすい／慎重に」に変更（ツールチップに数字）。
  - `docs/guide.html`: **「地合い」の節を追加**。リスクオンは危険ではないこと、1306.Tと200日線、3層（全体・広がり・セクター）＋決算の見方。
  - `docs/ops.html`: 用語集の「地合い」を修正（リスクオン＝危険ではない／全銘柄で計算／10銘柄未満は参考外）。
- **根拠・検証**:
  - 週足下向きを除いてから「25日線の上比率」を測ると、上昇中の銘柄だけを集めることになり上振れする。銀行は77銘柄中75銘柄が除外され、**2銘柄で0%**になっていた。
  - 変更前後の実測（2026-10-23データ）:

    | 対象 | 変更前（除外あり） | 変更後（全銘柄） |
    | :--- | :--- | :--- |
    | 全体・25日線上 | 75.9%（1,108） | **33.9%（2,913）** |
    | 全体・200日線上 | 86.1% | **52.0%** |
    | 銀行・25日線上 | 0.0%（**2**） | **0.0%（77）** |
    | 情報・通信業 | 83.0%（194） | **54.9%（328）** |
    | 電気機器 | 59.3%（59） | **18.2%（203）** |
    | 海運業 | 33.3%（6） | **18.2%（11）** |

  - `check_strategy_plan.py --mode eod --force` を実行し、**カシオ計算機（6952）が「買い入口2,340に到達したが条件NG（電気機器の25日線上18.2%（203銘柄））」**になることを確認。東計電算（4746）は情報・通信業54.9%で条件クリアのまま。
  - HTTP配信で `strategy.html` / `index.html` / `guide.html` の描画を確認。
- **影響・ロールバック**:
  - **カシオ計算機（6952）の買い条件がNGに変わります**（電気機器セクターが弱い）。銘柄選びの結論が1つ変わるため、`docs/strategy/status.json` / `events.json` も更新。
  - `sector_ok` の閾値30%は**据え置き**。全銘柄ベースでは厳しめになる可能性があるため、次回の作戦ノートで実データを見て再校正する。
  - `excluded` 自体は**残す**（買う候補を絞る用途では正しい）。変えたのは広がりの測り方だけ。
  - 戻す場合は該当の集計と表示を `git revert`。
- **関連**: `tools/check_strategy_plan.py` / `tools/prepare_strategy_note.py` / `docs/strategy.html` / `docs/index.html` / `docs/guide.html` / `docs/ops.html` / `docs/strategy/status.json` / `docs/strategy/events.json` / `AGENTS.md` / `PROJECT_STATUS.md`

### 作戦を「確定終値」で作る保証・更新不要スキップ・Discord通知（この変更）
- **commit**: この変更（確定終値・通知・ナビ整理）
- **種別**: ワークフロー / 運用 / UI / ドキュメント
- **変更**:
  - **`tools/plan_staleness.py` を追加**（読み取りのみ）。直近の**確定終値**（15:30より前なら前営業日）と取引履歴の最終約定日で、台帳を作り直す必要があるかを判定する。`0 FRESH` / `2 STALE_PRICE` / `3 STALE_TRADES` / `4 PARTIAL`（当日の途中データ）/ `5 NO_PLAN` / `6 NO_DATA`。
  - **`main8.py` の対象日を「15:30より前は前営業日」に変更**（`get_target_date_str`）。日中に走っても当日の途中の足を確定値として保存しない（遅延した朝のジョブがザラ場中に走る場合の対策）。営業日判定で祝日・週末もさかのぼる。
  - `prompts/strategy_note.md`: 手順の冒頭に「作り直す必要があるかの判定」を追加。**FRESHなら何も作らず終了**、**古いまま／途中データなら停止**（古い価格で台帳を作らない）。`data_date` は期待取引日、`trade_history_last_date` はCSVの最終約定日を必須に。`updated_at` を追加。
  - `tools/check_strategy_plan.py`: `--notify-plan` を追加（作戦更新の通知文）。通知の銘柄表記を **「銘柄名（コード）」** に統一。
  - **`notify_plan_update.yml` を追加**。`docs/strategy/active.json` が push されたら Discord に【作戦更新】を送る（`--mode eod --force --no-write --notify-plan`）。「更新不要」では送らない。
  - **`weekly_review.py` に Discord 通知**を追加（最新週の1通：約定件数・勝率・平均・TOPIX超過・ベスト/ワースト・来週の要点）。`weekly_review.yml` に `DISCORD_WEBHOOK_URL` を追加。
  - **8ページのヘッダーを統一**（スクリーナー / 今日の作戦 / 取引記録 / 振り返り / 作戦ノート / その他）。今日の作戦の「手動チェック」「データ更新（AI）」「再読み込み」は**「操作」**に集約（JS不要の `<details>`）。
  - `docs/ops.html` に**「どのページをいつ見るか」早見表**、確定終値の扱い、判定の分岐、通知4種（AI推奨/トリガー/作戦更新/週次）を追記。
- **根拠・検証**:
  - `plan_staleness.py` の実測: 2026-10-24時点で `STALE_PRICE`（期待 10/23 / 履歴 10/22）、`--date 2026-10-22T10:00` で `PARTIAL` を確認。
  - `check_strategy_plan.py --mode eod --force --no-write --notify-plan` が exit 0 で動作し、通知文（plan_id・基準日・更新時刻・保有/監視/見送り件数・今日やること）を確認。
  - `py_compile` で変更したPythonの構文を確認。8ページのHTMLタグ対応検証とChromeヘッドレス描画（ナビ・「その他」「操作」の開閉）を確認。
- **影響・ロールバック**:
  - **日中に `main8.py` を実行しても当日の途中値は入らなくなります**（スクリーナーは前日終値のまま）。日中の現在値は「今日の作戦」が見ます。
  - 土日・祝日に手動更新すると、直近の営業日を対象にします（欠損した回を埋められます）。
  - 作戦の push ごとにDiscord通知が飛びます（1日に複数回更新すれば複数回）。
  - 戻す場合は `git revert`。`main8.py` の対象日は `(now.hour, now.minute) >= (15, 30)` を `now.hour >= 9` に戻す。
- **関連**: `tools/plan_staleness.py` / `main8.py` / `tools/check_strategy_plan.py` / `prompts/strategy_note.md` / `.github/workflows/notify_plan_update.yml` / `.github/workflows/weekly_review.yml` / `back_tester/weekly_review.py` / `docs/*.html` / `AGENTS.md` / `PROJECT_STATUS.md`

---

## 2026-10-23

### 作戦台帳を10/23の約定に合わせて更新（この変更）
- **commit**: この変更（台帳更新 10/23）
- **種別**: 作戦台帳 / データ
- **変更**:
  - `docs/strategy/active.json` の `positions` を **エアトリ（6191）100株のみ**に更新。
  - 三井松島HD（1518）＝OCO 2,190円で損切り、ヤマハ発動機（7272）＝引け1,772.7円で手仕舞いを `closed` に記録（実現損 -9,500円 / -9,130円、合計 -18,630円）。
  - カシオ計算機（6952）は10/23に20日高値2,333円を上抜け（引け2,357円）。追わず、**2,340円の押し目再テスト・損切2,255円**に付け替え。
  - 川崎汽船（9107）は `watch_only` / 優先度Cへ。**終値で25日線3,362円を回復するまで買わない**、決算11/4のため10/30以降は新規停止。
  - `rules` に「新規は1銘柄だけ・1取引リスク1万円以内」「OCOは証券会社側に必ず置く」を追記。
- **根拠・検証**:
  - 10/23の実約定（証券会社の約定照会）と、yfinance 5分足の終値・高安（9107 3,329円 / 6952 2,357円）、`docs/history/latest.json.gz` の25日線・20日高値を突き合わせ。
  - 海運は日本郵船 -2.2%、商船三井 -2.7%、川崎汽船 -2.3%（TOPIX連動ETF -1.16%）で、個別材料ではなくセクター全体安と判断。
  - カシオは 2,357円・損切2,122円だとリワード/リスク1.2倍。押し目2,340円・損切2,255円なら約3.0倍。
  - `python -m json.tool docs/strategy/active.json` で構文確認済み。
- **影響・ロールバック**: 売買判断の基準が変わる（新規は1銘柄、9107は買わない）。bot（`check_strategy_plan.py`）は次回実行から新台帳を読む。戻す場合は `git revert`。
- **関連**: `docs/strategy/active.json` / `docs/strategy.html`（次回監視で自動更新）

---

### 運用マニュアル（`docs/ops.html`）を追加
- **commit**: この変更（運用マニュアル）
- **種別**: ドキュメント / UI
- **変更**:
  - `docs/ops.html` を追加。「裏で自動で動くこと」と「自分が手動でやること」を1ページに整理。
    - 1日の時刻表（04:17 / 06:17 / 09:00 / 09:05〜15:05 / 15:30 / 17:17 / 19:17 / 20:17 / 21:17 / 土09:00 / 第1土21:00）
    - 自動6本（`daily_main8` / `daily_main8_ai` / `plan_check_intraday` / `weekly_review` / `run_walkforward` / `refresh_data_ai`）の内容・出力・失敗時
    - 手動（朝のOCO確認、売買後の台帳更新、夜・週末の作戦ノート、データ更新、PCコマンド、月次確認）
    - 画面の役割分担（要約／実行／記録）、通知の意味、制約、ファイル早見表、Q&A、用語集
  - `index.html` / `strategy.html` / `weekend.html` / `guide.html` に「運用マニュアル」リンクを追加。
  - `docs/strategy.html` と `docs/guide.html` に「日中の監視は**分析用ではなく執行の見張り番**」「Actionsの遅延で**1〜2時間遅れの後追い検知**」「**通知が来ない≠安全**（OCOが本体）」を明記。
  - `docs/weekend.html` に「このノートは作成時点の記録。最新の水準は今日の作戦で確認」を追記。
  - `PROJECT_STATUS.md` に `ops.html`・日次監視の位置づけ・**11月中旬の効果測定タスク**を追加。`AGENTS.md` のトリガー監視に同じ注意を追加。
- **根拠・検証**:
  - 各ワークフローの `cron` と実行ステップ、`tools/*.py` のCLI引数を実装から確認して記載。
  - GitHub Actions API で scheduled 実行を集計（`daily_main8` n=44）。**遅延は中央値+100分・最大+223分、予定の約6割しか発火していない**ことを確認し、マニュアルの制約に反映。
  - `docs/strategy/events.json` に intraday 由来の検知がまだ0件であることも確認（効果測定の判断材料）。
  - HTMLタグの対応検証と、Chromeヘッドレスでの描画（上部・下部・末尾）を確認。
- **影響・ロールバック**: 挙動変更なし（ページ追加と文言のみ）。cron・スクリプト・台帳は未変更。戻す場合は `docs/ops.html` と各リンク・追記を `git revert`。
- **関連**: `docs/ops.html` / `docs/index.html` / `docs/strategy.html` / `docs/weekend.html` / `docs/guide.html` / `PROJECT_STATUS.md` / `AGENTS.md`

---

## 2026-10-22

### 作戦ノートの銘柄表記を「銘柄名（コード）」に統一（この変更）
- **commit**: この変更（銘柄表記ルール）
- **種別**: ドキュメント / プロンプト
- **変更**:
  - `AGENTS.md` の話し方・言語ルールに「銘柄はコードだけで書かず、必ず『銘柄名（コード）』にする」を追加。
  - `prompts/strategy_note.md` の公開ページルールにも同じ表記ルールを追加。
  - 最新ノート `docs/weekend/2026-10-22-1815.json` と `docs/weekend/index.json` のコードだけの表記を「銘柄名（コード）」へ修正。
- **根拠・検証**: コードだけでは銘柄が分かりにくいとの指摘。JSONの構文検証と表示確認を実施。
- **影響・ロールバック**: 今後の作戦ノート・会話の表記が変わる。台帳の `code` フィールドは従来どおりコードのみ。戻す場合は該当ルールとノート表記を `git revert`。
- **関連**: `AGENTS.md` / `prompts/strategy_note.md` / `docs/weekend/2026-10-22-1815.json` / `docs/weekend/index.json`

### 作戦ノート作成前のデータ鮮度チェック（この変更）
- **commit**: この変更（データ鮮度チェック）
- **種別**: 運用 / ワークフロー / ドキュメント
- **変更**:
  - `tools/refresh_data_if_stale.py` を追加。JPXカレンダーで期待する取引日を求め、`docs/history` の日付・`recommendations.json` の日付・AI価格と最新終値のズレを確認する。
  - 古ければ `main8.py` を実行。AIキーがあれば `--ai --force-ai`、なければテクニカルのみ更新し、AIが古いままなら警告する。
  - `prompts/strategy_note.md` と `.opencode/command/strategy-note.md` の作成前に鮮度チェックを追加。
  - `refresh_data_ai.yml` を追加。スマホからもスクリーナー＋AIを手動更新できる。
  - `docs/strategy.html` に「データ更新（AI）」ボタンを追加。
  - `check_strategy_plan.py` の履歴フォールバック時、`data_asof` に `history` ではなく実際の取引日を入れるよう修正。
- **根拠・検証**: 手動実行は平日夜・週末が中心で、AIが前日価格のままになる問題（例: 8541のAI 3,255 vs 最新 3,455）を防ぐ。`tools/refresh_data_if_stale.py --check` で期待日2026-10-22、履歴2026-10-21、AI古い・価格ズレ3件を検出。
- **影響・ロールバック**: 鮮度チェックと更新に数分かかる場合がある。AIキーがないローカルではテクニカルのみ。戻す場合は追加スクリプト・ワークフロー・プロンプトの手順を `git revert`。
- **関連**: `tools/refresh_data_if_stale.py` / `prompts/strategy_note.md` / `.opencode/command/strategy-note.md` / `.github/workflows/refresh_data_ai.yml` / `docs/strategy.html` / `docs/guide.html` / `AGENTS.md` / `PROJECT_STATUS.md`

### 作戦トリガー監視を60分間隔に変更（この変更）
- **commit**: この変更（60分間隔）
- **種別**: ワークフロー / ドキュメント
- **変更**:
  - `plan_check_intraday.yml` の cron を `*/30 0-6 * * 1-5` から `5 0-6 * * 1-5` に変更。**平日09:05〜15:05 JSTの1日7回**にした。
  - `docs/strategy.html` に「手動チェック」リンクを追加（GitHub Actions の Run workflow へ）。
  - `AGENTS.md` / `PROJECT_STATUS.md` / `docs/guide.html` の表記を60分に統一。
- **根拠・検証**: 30分間隔は細かすぎ、GitHub Actions の遅延もあり、日中の大まかな接近/到達の把握に絞る。ローカルで `tools/check_strategy_plan.py` の動作は確認済み。
- **影響・ロールバック**: 通知は最大60分遅れる。損切りは証券会社のOCOを必ず併用。戻す場合は cron を `*/30 0-6 * * 1-5` に戻す。
- **関連**: `.github/workflows/plan_check_intraday.yml` / `docs/strategy.html` / `AGENTS.md` / `PROJECT_STATUS.md` / `docs/guide.html`

### 作戦台帳・トリガー監視・今日の作戦（この変更）
- **commit**: この変更（作戦台帳とトリガー監視）
- **種別**: 運用 / UI / ワークフロー
- **変更**:
  - `docs/strategy/active.json`（作戦台帳）、`status.json`（現在状態）、`events.json`（トリガー履歴）を追加。保有は**銘柄コードとOCO水準のみ**で、数量・損益額は持たない。
  - `tools/check_strategy_plan.py` を追加。価格トリガー（押し目/ブレイク/損切/利確）、条件トリガー（地合い/セクター/決算）、期限切れを判定し、状態変化だけDiscord通知する。
  - `docs/strategy.html`（今日の作戦）を追加。スクリーナー上部に「今日の作戦」カードと、一覧の「作戦」バッジを追加。
  - `plan_check_intraday.yml` を追加。**平日9:00〜15:30 JSTのみ30分間隔**でチェック（後に60分間隔へ変更）。`daily_main8.yml`（17時台）と `daily_main8_ai.yml`（AI実行後）にも引け後チェックを追加。
  - `prompts/strategy_note.md` と `tools/prepare_strategy_note.py` を追加。opencode以外（Claude Code / Codex / Cursor / Gemini CLI）でも同じ手順で作戦ノート・台帳を作れるようにした。`.opencode/command/strategy-note.md` は汎用プロンプトを読む薄いラッパーに変更。
- **根拠・検証**: `python tools/prepare_strategy_note.py`、`python tools/check_strategy_plan.py --mode eod --force`、`strategy.html` と `index.html` のヘッドレス描画を確認。2026-10-22時点で1518の損切接近（2,192まで0.4%）、4746の買い入口接近（2,000まで1.0%）を検出。
- **影響・ロールバック**: 既存ページの挙動は維持。通知は状態変化のみ。自動発注はしない。戻す場合は追加ファイル・ワークフロー・リンクを `git revert`。
- **関連**: `docs/strategy/*` / `docs/strategy.html` / `tools/check_strategy_plan.py` / `tools/prepare_strategy_note.py` / `prompts/strategy_note.md` / `.github/workflows/plan_check_intraday.yml` / `docs/index.html` / `AGENTS.md`

### 作戦ノートの一発生成（/strategy-note）（この変更）
- **commit**: この変更（作戦ノート自動化）
- **種別**: 運用 / ドキュメント / UI
- **変更**:
  - `.opencode/command/strategy-note.md` を追加。最新の `tradehistory(JP)_*.csv` と市場データから、起動時点の作戦ノートを生成し、`docs/weekend/{timestamp}.json` と `docs/weekend/index.json` を更新して push する。
  - `tools/prepare_strategy_note.ps1` を追加。最新CSVの自動検出、FIFOでの保有・実現損益、地合い・セクター・最新ピック・週次・プランを `tools/out/strategy_context.json` に出力する。
  - 作戦ノートをタイムスタンプ式（`id` / `created_at` / `data_date` / `trade_history_last_date` / `trigger`）に拡張。`docs/weekend.html` は作成日時で切り替え可能。
  - 初回ノートとして `docs/weekend/2026-10-22-1512.json` を追加（10-21基準、保有3銘柄のOCO整理）。
  - `.gitignore` に `tradehistory*.csv` と `tools/out/` を追加。
  - `AGENTS.md` に「あいまいなら必ず質問」「作戦ノートは `/strategy-note`」を追記。
  - `docs/guide.html` に作戦ノートの使い方を追加。
- **根拠・検証**: `powershell -NoProfile -ExecutionPolicy Bypass -File tools/prepare_strategy_note.ps1` で最新CSV（`tradehistory(JP)_20261022.csv`）を読み、保有3銘柄・地合い・最新ピックをJSON出力。JSON構文チェックとローカルHTTP配信を確認。
- **影響・ロールバック**: 既存ページの挙動は維持。戻す場合はコマンド・スクリプト・ページ変更を `git revert`。
- **関連**: `.opencode/command/strategy-note.md` / `tools/prepare_strategy_note.ps1` / `docs/weekend.html` / `docs/weekend/*` / `docs/guide.html` / `AGENTS.md` / `.gitignore`

## 2026-10-18

### 価格レンジ表示を全銘柄化し、ソート固定を解除（この変更）
- **commit**: この変更（レンジ表示の全銘柄化）
- **種別**: UI / スクリーナー
- **変更**:
  - `docs/index.html` の「¥3,000未満」表示を、レンジAIの「推奨＋様子見」だけではなく**価格帯内の全銘柄**に変更。AI判定はレンジAIの評価済み銘柄だけ参考表示する。
  - レンジ表示中に `aiRankOf` を無条件で先に適用していた**強制AI順ソートを削除**。全体/レンジとも「スコア順」「AI推奨順」など選択中のソートを常に尊重し、既定はスコア順。
  - ボタン・注記・AI推奨0件時の文言を「全銘柄表示 / レンジAI評価は参考」に統一。
  - `docs/guide.html` に母集団トグルの意味、スコア順（検証済み）とAI推奨順（参考）の使い分けを追記。
  - `PROJECT_STATUS.md` のフロント仕様（レンジ表示・AI判定フィルタ・`price_filter`）を実装に合わせて更新。
  - `AGENTS.md` に「ツール変更時は関連資料も同じ変更でメンテする」ルールを明記。
- **根拠・検証**: 強制ソートは `docs/index.html` の `isRangeView()` 分岐が原因で、スコア順を選んでも順位が変わらない状態だった。ローカル表示（Edgeヘッドレス）で、`STOCKS=2,906` / 「¥3,000未満」スコア絞り込みなし=961件 / 既定スコア70以上=157件を確認。レンジ表示でAI未評価の銘柄（例: 1379）も表示され、スコア降順=true、AI推奨順の先頭=7272（レンジAI 1位）を確認。
- **影響・ロールバック**: レンジ表示の件数が約10件から価格帯内の全銘柄（既定フィルタ適用時で961件）に増える。AI判定は評価済み銘柄のみ表示。戻す場合は本変更を `git revert`。
- **関連**: `docs/index.html` / `docs/guide.html` / `PROJECT_STATUS.md` / `AGENTS.md`

### 週末作戦ノートページ（この変更）
- **commit**: この変更（週末ノート追加）
- **種別**: ドキュメント / UI
- **変更**:
  - `docs/weekend.html` を追加。`docs/weekend/index.json` と `docs/weekend/{date}.json` を読み込み、週末の分析・来週の作戦・リスク管理をスマホで表示する。
  - 初回ノートとして `docs/weekend/2026-10-18.json` を追加（10-16基準のW43作戦）。
  - `docs/index.html` と `docs/journal.html` のヘッダーに「週末作戦ノート」リンクを追加。
- **根拠・検証**: JSONの構文チェックと、ページの読み込み経路（`weekend/index.json` → `weekend/{date}.json`）を確認。
- **影響・ロールバック**: 既存ページの挙動には影響なし。戻す場合は `docs/weekend.html`・`docs/weekend/`・各ヘッダーのリンクを削除。
- **関連**: `docs/weekend.html` / `docs/weekend/*` / `docs/index.html` / `docs/journal.html`

### AGENTS.mdをやさしい表現に刷新（この変更）
- **commit**: この変更（AGENTS刷新）
- **種別**: ドキュメント / 運用
- **変更**:
  - 必須ルール（日本語のみ・同期・CHANGELOG・ワークフロー・個人データ非公開）は維持しつつ、話し方・手順・週末ノートの書き方を平易な日本語に整理。
  - ペルソナを「現場で回している金融分析のプロ」に調整し、結論先出し・用語解説・反証併記・行動レベルの提案を明記。
  - 週末ノートの追加手順（`docs/weekend/`）を追記。
- **根拠・検証**: 既存の必須ルールが残っていることを確認。
- **影響・ロールバック**: 運用ルールの表現変更のみ。`git revert` で戻せる。
- **関連**: `AGENTS.md`

### AIプロンプト: 型サマリ＋過去検証メモ（e45d111）
- **commit**: e45d111
- **種別**: AIプロンプト / スクリーナー
- **変更**:
  - 直近3日以内の型（GC(20,60) / DC(5,25) / DC(20,60) / ダブルボトム / レンジ / カップ / フラッグ）を `pattern_summary` として候補に付与し、プロンプトに `型:` 行を追加。
  - システムプロンプト（日次・週次プラン）に**過去検証メモ**を追加（GC(20,60)直後・ダブルボトム・フラッグは平均劣後、DC直後・押し目は相対良好／参考程度）。
  - `PROMPT_VERSION = 2026-10-18-1`。
- **根拠・検証**: `research_patterns.py` / `research_upside.py` の結果。プロンプト生成テストで型行・メモ・版更新を確認。
- **影響・ロールバック**: 次回AI実行から新プロンプト。戻す場合は `git revert e45d111`。
- **関連**: `common/patterns.py` / `main8.py` / `back_tester/weekly_review.py` / `common/version.py`

### スコアv3（3edc76c）
- **commit**: 3edc76c
- **種別**: スコア / パラメータ
- **変更**:
  - 重み: `sma200_slope 30 / pos_52w 25 / liquidity 20 / dist_sma200 15 / ret_120d 10`。
  - `dist_sma200` は +20%で満点・**+40%超は減衰**、`ret_120d` は +60%で満点・**+120%超は減衰**（行き過ぎの減点）。
  - 式を `common/features.score_series_from_feat` に一本化（スクリーナー/BT共有）。
- **根拠・検証**: `back_tester/validate_score.py`（OOS）。5日 上位5期待値 **+0.27% → +0.66%**、大負け率 **13.9% → 8.5%**。20日 **1.27% → 3.23%**、大負け **13.2% → 5.2%**。学習期(〜2024)/検証期(2025〜)の両方で改善。
- **影響・ロールバック**: 候補が大型・高流動性寄りになり、宝くじ的な小型の大勝ちは減る。戻す場合は `git revert 3edc76c`（研究・タグも同時に戻る点に注意）。
- **関連**: `common/features.py` / `back_tester/backtest_rolling_walkforward.py` / `docs/strategy_params.json`

### 研究基盤: 型・右裾・スコア検証（3edc76c）
- **commit**: 3edc76c
- **種別**: バックテスト / 研究
- **変更**:
  - `common/patterns.py`（型の機械検出・先読み排除）。
  - `back_tester/research_patterns.py`（型のイベントスタディ）。
  - `back_tester/research_upside.py`（右裾＋上位K期待値。**オフライン既定・進捗バー・ディスクキャッシュ・`--max-minutes`**）。
  - `back_tester/validate_score.py`（v2 vs v3 の高速比較）。
- **根拠・検証**: 型はGC(20,60)/ダブルボトム/フラッグが平均劣後、DC/カップ/押し目継続が相対良好。右裾は `sma200_slope` と流動性が頑健、`atr_pct` はリフト大だが期待値マイナス。
- **影響・ロールバック**: 研究専用（本番スコア・paramsへの自動反映なし）。不要ならファイル削除で戻せる。
- **関連**: `back_tester/results/research_patterns.*` / `research_upside.*`

### 実験タグ: score_version / experiment_id（3edc76c）
- **commit**: 3edc76c
- **種別**: スコア / 週次答え合わせ
- **変更**:
  - `common/version.py` に `SCORE_VERSION = v3-research_upside-2026-10-18` / `SCORE_EXPERIMENT = research_upside_v3_2026-10`。
  - `docs/picks/{date}.json`・`docs/history/meta.json`・`docs/recommendations*.json`・週次JSON/MD・`weekly.html` に刻印。
- **根拠・検証**: 10-16のAI手動実行とW42レビュー再生成で、タグがJSON・MD・画面に出ることを確認（データ更新コミットは `5b2ade0` / `4e44700`）。
- **影響・ロールバック**: 週次で「どの週がv3か」を追跡可能。不要なら表示のみ外せる。
- **関連**: `main8.py` / `back_tester/weekly_review.py` / `docs/weekly.html`

### AIワークフローに date 入力（330ff1b）
- **commit**: 330ff1b
- **種別**: ワークフロー / 運用
- **変更**:
  - `daily_main8_ai.yml` の `workflow_dispatch` に `date`（YYYY-MM-DD）入力を追加。
  - `main8.py` に `--offline` / `--date`（テスト用・既定OFF）を追加。
- **根拠・検証**: 非営業日でも直近取引日を指定してAIを手動実行できる。10-16指定で実行成功。
- **影響・ロールバック**: 既定は空欄/従来通り。戻す場合は `git revert 330ff1b`（main8側は 3edc76c に含まれる）。
- **関連**: `.github/workflows/daily_main8_ai.yml` / `main8.py`

### ドキュメント整理（e45d111）
- **commit**: e45d111
- **種別**: ドキュメント
- **変更**: `PROJECT_STATUS.md` 冒頭に現状サマリ、`IMPROVEMENT_PLAN.md` に現行差分、`AGENTS.md` に必読順、`back_tester/README.md` に研究スクリプトを追記。
- **関連**: `AGENTS.md` / `PROJECT_STATUS.md` / `IMPROVEMENT_PLAN.md` / `back_tester/README.md`

## 2026-10-15

### AGENTS: 分析依頼時のリモート同期ルール（6bd806a）
- **commit**: 6bd806a
- **種別**: 運用 / ドキュメント
- **変更**: 分析・推奨・答え合わせ等では、内容判断で `git fetch origin main` → 必要なら `git pull --rebase --autostash` し、参照時点を明示するルールを追加。
- **影響・ロールバック**: 運用ルールのみ。`git revert 6bd806a`。

## 2026-10以前（概要）

日付付きの詳細は残っていないため、概要のみ [`PROJECT_STATUS.md`](PROJECT_STATUS.md) の「12. 主要な変更履歴（概要）」に集約しています。主なもの:
- 単一リポジトリ統合、Gemini→DeepSeek切替、ニュース源（Google News RSS）
- スコア再設計（Phase 0→1→2）
- 高値掴み防止（`entry_guard` / `entry_type`）
- 週次答え合わせ（OCO・持ち越し採点・`weekly_feedback`・来週の作戦）
- 履歴gzip化、価格レンジ第2推奨、フロント再設計

---

## 書き方（テンプレート）

```md
## YYYY-MM-DD

### 変更の要約（commit）
- **commit**: xxxxxxx
- **種別**: スコア / スクリーナー / バックテスト / プロンプト / パラメータ / ワークフロー / 研究 / ドキュメント
- **変更**: 何をどう変えたか（数値・閾値・式・ファイル）
- **根拠・検証**: OOS結果・検証コマンド・サンプル数
- **影響・ロールバック**: 期待される影響、戻し方（git revert 等）
- **関連**: 主要ファイル
```
