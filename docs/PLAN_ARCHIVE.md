# PLAN_ARCHIVE.md（完了済みフェーズ・過去ログ倉庫）

> **通常セッションでは読み込まないこと。**
> ここは、完了済みの開発フェーズや過去の経緯を退避しておく倉庫です。
> 現行のルールは [`AGENTS.md`](../AGENTS.md)、現在地と次の1手は [`docs/PLAN.md`](PLAN.md)、現行仕様の正は [`PROJECT_STATUS.md`](../PROJECT_STATUS.md) を参照してください。
> 日付・コミット単位の詳細な変更履歴は [`CHANGELOG.md`](../CHANGELOG.md) にあります。

---

## 2026-12-15 完了：中核ロジックの最小自動テスト整備（6件 PASS）
- [`tests/test_core_logic.py`](../tests/test_core_logic.py) を新設し、オフライン・API課金なしで数秒以内に完了する6件の自動テストを整備（`Ran 6 tests in 0.002s / OK`）。
  - `common/features.py`: v3スコア非線形減点、価格帯フィルター（1,200円境界＋CLI上書き）、過熱度別エントリー判定（low/moderate/strong/extreme）。
  - `tools/check_strategy_plan.py`: 保有OCO判定（損切・利確・同日損切優先・最大保有日）、押し目到達＆寄り付き前誤到達防止（`allow_trigger=False`）・条件NGブロック、セクター10銘柄未満NGガード。
- 既存コード・`docs/strategy_params.json`・出力JSONスキーマは一切未変更。

---

## 2026-12-13 完了：ドキュメント3ファイル分離（AGENTS / PLAN / PLAN_ARCHIVE）
- [`AGENTS.md`](../AGENTS.md) を不変ルール中心（31行）へスリム化し、詳細手順を [`docs/OPS_COMMANDS.md`](OPS_COMMANDS.md) へ分離。
- [`docs/PLAN.md`](PLAN.md) と本ファイル（`docs/PLAN_ARCHIVE.md`）を新設。
- [`PROJECT_STATUS.md`](../PROJECT_STATUS.md) から完了済みタスク・過去履歴概要を本ファイルへ退避し、Gemini Grounding / `PROMPT_VERSION` の記述矛盾を解消。

---

## 2026-11-14〜2026-11-22 完了フェーズ（旧 `PROJECT_STATUS.md` サマリより退避）

### 2026-11-22：Gemini Google Search Grounding 4人合議制・Discord Embed 改善
- 一次選別（DeepSeek）後の上位最大10銘柄に対し、Gemini API（`google_search`・二段構成）で4人の専門家（材料精査官・需給織り込み判定官・悪魔の代弁者・投資委員長）による合議を導入（`PROMPT_VERSION = 2026-11-22-1`）。
- 決算7暦日以内・拒否権発動・出尽くし警戒（`priced_in`）は機械的に `recommend` → `watch` へ格下げし、`docs/ai_analysis/{date}_grounding.json` へキャッシュ。
- 週次プラン（`weekly_review.py`）と自律ブリーフィング（`tools/daily_briefing.py`）にも同プロセスを統一導入し、Discord Embed カード表示・トークン消費ログを整備。

### 2026-11-17：自律ブリーフィング＆GAS定刻起動
- `tools/daily_briefing.py` & `.github/workflows/daily_briefing.yml` を追加（朝・昼・引け前・夜の4枠で東証営業日判定・5分足・セクター比較・CSV更新催促・Gemini Grounding 要約を配信）。
- `tools/check_strategy_plan.py` の `yfinance` 1.7.0 MultiIndex `KeyError: ['Close']` を修正。
- `tools/gas/trigger_workflows.gs` を追加（GitHub Actions cron 遅延対策として GAS から定刻 `workflow_dispatch` 起動）。

### 2026-11-15：不具合修正・キャッシュキー改善・日中自動監視の停止
- `main8.py`: `_diff_counts()` の `.json.gz` 読込対応、推奨株数計算への `portfolio.max_risk_per_trade_jpy`（5,000円上限）適用。
- `back_tester/weekly_review.py` & `weekly_review.yml`: `build_next_week_plan()` のキャッシュキーに `score_version` / `prompt_version` と `--force-plan` を追加、`notify_weekly_result()` の参照キー修正、Actions キャッシュキーを `docs/history/dates.json` ハッシュ基準へ変更。
- `plan_check_intraday.yml`: 効果測定（10/25以降の日中発火0件・Actions 遅延中央値約100分）に基づき平日60分間隔の自動スケジュールを停止（案C採用）。日中は証券会社OCO＋手動実行、自動監視は引け後EODへ集約。

### 2026-11-14：v3 初回ウォークフォワード検証（15フォールド）
- スコア分位分析（H=5日）: 上位−下位スプレッド **+0.391%** / Spearman **+0.919** / プラス期間率 **73.3%（11/15）**。
- 株価帯別 OOS: 低位（500〜1,000円）PF 2.25・期待値 +4.26%、中低位（1,000〜2,000円）PF 2.22・期待値 +5.44% がガード通過し `max_hold_days=40` が `docs/strategy_params.json` へ自動反映。
- 過熱度別エントリー比較: 過熱度 low は成行優位（PF 1.43 vs 1.36）、moderate（PF 1.53 vs 1.02）・high（PF 2.50 vs 0.90）は押し目指値優位。

---

## 2026-10 以前の主要な変更履歴（旧 `PROJECT_STATUS.md` §12 より退避）

- 単一リポジトリ統合（`back_tester` を `Stock_app` へ統合、旧リポジトリはアーカイブ）。
- Gemini モデル名修正＋リトライ／クォータ対応・応答コード正規化。
- 一覧の AI 順位・判定バッジ、日付整合、AI推奨順ソート。
- スコア再設計（Phase 0→1→2、トレンド合成）。
- 資金配分ガイド・推奨株数、決算接近の警告、ルール基本エグジット、地合い表示。
- バックテストに選定エッジ検証・地合い比較・同時保有数比較を追加し、自動反映を単一リポジトリで実現。
- 高値掴み防止：過熱指標と `entry_type` / `entry_guard`、成行 vs 押し目指値比較とガード付き自動反映を導入。
- 一覧・モーダル再設計：ヘッダークリックソート、レスポンシブ列制御、検証済み優先のモーダル構成、旧固定PFバッジの廃止。
- AI抽象化（gemini / deepseek）、ニュース源を Google News RSS 既定化、`max_output_stocks` によるJSON切れ対策、DeepSeek既定化。
- 初心者向け見方ガイド `docs/guide.html` 新設。
- 週次答え合わせ（`weekly_review.py` / `docs/weekly.html`）新設、非営業日スキップ、OCOベース採点と `carryover_weeks=5` 持ち越し採点、来週の作戦（`docs/weekly/plan.json`）追加。
- 容量対策：`history_keep_days`(90)、`data/stocks.db` コミット停止、履歴の gzip 化（`.json.gz`・約85%削減）、`tools/cleanup_git_history.*` 追加。
- 価格レンジの第2推奨（母集団分割：`picks_in_range` / `range.stocks`）とフロントの母集団トグル本実装。
- スコアv3（2026-10-18）：`sma200_slope`/流動性強化、行き過ぎ非線形減点、式を `common/features.score_series_from_feat` へ一本化。
- 研究基盤（`common/patterns.py`、`research_patterns.py`、`research_upside.py`、`validate_score.py`）と実験タグ（`score_version` / `experiment_id`）導入。
- AIプロンプトへの型サマリ行＋過去検証メモ注入、`main8.py --offline` / `--date` テスト機能追加。
