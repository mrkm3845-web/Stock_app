# プロジェクト現状ステータス（最新）

> このファイルが「いま何が実装済みか（現行仕様・パラメータ・制約）」の正です。
> 新しいセッションではまず **[`AGENTS.md`](AGENTS.md) と [`docs/PLAN.md`](docs/PLAN.md)** を読み、仕様詳細が必要なときだけ本ファイルと [`back_tester/README.md`](back_tester/README.md) を参照してください。
> 運用手順（同期・Actions起動・作戦ノート／台帳更新）は [`docs/OPS_COMMANDS.md`](docs/OPS_COMMANDS.md)、過去フェーズの記録は [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md)、旧設計背景は [`IMPROVEMENT_PLAN.md`](IMPROVEMENT_PLAN.md) へ分離しています。

---

## 現状サマリ（2026-12 時点）

**ドキュメントの役割**
- [`AGENTS.md`](AGENTS.md): 全セッション共通の不変ルール（薄く保つ）。
- [`docs/PLAN.md`](docs/PLAN.md): 現在地と**今回やる1フェーズ**（最初に読む）。
- **このファイル（PROJECT_STATUS.md）**: 現行仕様・パラメータ・既知の制約の**正**。
- [`docs/OPS_COMMANDS.md`](docs/OPS_COMMANDS.md): データ同期・ワークフロー起動・作戦ノート／台帳の運用手順。
- [`back_tester/README.md`](back_tester/README.md): バックテスト／研究スクリプトの仕様と実行方法。
- [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) / [`IMPROVEMENT_PLAN.md`](IMPROVEMENT_PLAN.md): 完了済みログ・旧設計背景（通常は読まない）。

**現行スコア = v3（トレンド＋流動性）**
- 重み: `sma200_slope 30 / pos_52w 25 / liquidity 20 / dist_sma200 15 / ret_120d 10`
- 非線形: `dist_sma200` は +20%で満点・**+40%超は減衰**、`ret_120d` は +60%で満点・**+120%超は減衰**
- 式は [`common/features.py`](common/features.py) の `score_series_from_feat` に一本化（スクリーナー/BT共有）
- 根拠: 右裾研究 [`research_upside.py`](back_tester/research_upside.py)＋[`validate_score.py`](back_tester/validate_score.py)（5日上位5期待値 +0.27%→+0.66%、大負け率 13.9%→8.5%）、および 2026-11-14 ウォークフォワード検証（15フォールド・上位−下位スプレッド +0.391% / Spearman +0.919 / 低位・中低位 `max_hold_days=40` 自動反映済み）

**実験タグ（重要）**
- `score_version = v3-research_upside-2026-10-18` / `experiment_id = research_upside_v3_2026-10`（[`common/version.py`](common/version.py)）
- 保存: `docs/picks/{date}.json`・`docs/history/meta.json`・`docs/recommendations*.json`・`docs/weekly/plan.json`・週次レポート

**AIプロンプト・Web裏取り・ブリーフィング（現行仕様）**
- `PROMPT_VERSION = 2026-11-22-1`（型サマリ行＋過去検証メモ＋過熱度別エントリー指針を注入）
- **Gemini Google Search Grounding（Stage 2.5・4人合議制）**: 一次選別（DeepSeek）後の上位最大10銘柄に対し、Gemini API（`google_search`・二段構成）で4人の専門家（材料精査・需給織り込み・悪魔の代弁者・投資委員長）が合議。決算7暦日以内・拒否権発動・出尽くし警戒（`priced_in`）は機械的に `recommend` → `watch` へ格下げし、`docs/ai_analysis/{date}_grounding.json` へキャッシュ。週次プラン（`weekly_review.py`）と自律ブリーフィング（`tools/daily_briefing.py`）にも同プロセスを統一導入。
- **自律ブリーフィング＆GAS定刻起動・通知3層制御**: [`tools/daily_briefing.py`](tools/daily_briefing.py)（`morning`/`midday`/`preclose`/`evening` の4枠を Discord Embed で配信。`evaluate_recommendation_candidate()` で最新 `sector_colors.json`・保有セクター重複・100株予算・想定損失枠・決算接近・現在値ベースの期待RR／飛び乗り警戒を機械判定して優先整列）と [`tools/gas/trigger_workflows.gs`](tools/gas/trigger_workflows.gs)（祝日・週内営業日対応の定刻 `workflow_dispatch` 起動）が稼働中。全スクリプトの東証営業日判定とDiscord通知可否は [`common/market_calendar.py`](common/market_calendar.py) の3層ポリシー（層1: 東証営業日のみ／層2: 当該週に東証営業日あり／層3: 常時通知）に一元化。

> 次に進める1フェーズと完了条件は [`docs/PLAN.md`](docs/PLAN.md)、過去の完了ログ（2026-11以前の改修詳細）は [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) を参照。

---

## 0. 30秒サマリ

- 日本株スクリーナー（プライム+スタンダード 約3,100銘柄）。全銘柄をスキャン → **スコア上位40を候補に AI（Gemini/DeepSeek 切替可）が順位付け** → 「推奨/様子見」を提示。AI入力には **Google News RSS の材料**を注入。
- **現行スコアは v3（トレンド＋流動性）**: 200日線傾き30 / 52週高値位置25 / 流動性20 / 200日線乖離15（+40%超は減点）/ 120日リターン10（+120%超は減点）。詳細は冒頭の「2026-11-15 現状サマリ」。
- バックテストは**同一リポジトリ内の [`back_tester/`](back_tester/)**。**毎月 第1土曜にガード付きで `docs/strategy_params.json` へ自動反映**。
- **週次答え合わせ** [`back_tester/weekly_review.py`](back_tester/weekly_review.py) を運用中。日々の推奨・技術上位を1週間（月〜金）単位で実際の値動きと突き合わせ、**毎週 土曜09:00 JSTに `docs/weekly.html`・`docs/weekly/ledger.json`・`docs/ai_playbook.json`（[`docs/playbook.html`](docs/playbook.html)）へ自動生成**。
- フロントは GitHub Pages（[`docs/index.html`](docs/index.html) / [`docs/strategy.html`](docs/strategy.html) / [`docs/journal.html`](docs/journal.html) / [`docs/weekly.html`](docs/weekly.html) / [`docs/weekend.html`](docs/weekend.html) / [`docs/playbook.html`](docs/playbook.html) / [`docs/guide.html`](docs/guide.html) / [`docs/ops.html`](docs/ops.html)）。
- ワークフローは8本（技術スクリーニング / AI分析 / 自律ブリーフィング / 月次バックテスト / 週次答え合わせ / 作戦トリガー手動チェック / 手動データ更新 / 作戦更新通知）。

---

## 1. リポジトリ構成

- **単一リポジトリ（`Stock_app`）**。バックテストは [`back_tester/`](back_tester/) 配下。
- 旧 `back_tester` リポジトリ（別リポジトリ）は **GitHub 上でアーカイブ済み**（読み取り専用・履歴のバックアップ）。
- `common/`（`config.py` / `features.py`）と `docs/strategy_params.json` は**リポジトリ直下で単一管理**（複製なし）。
- `main.py`〜`main7.py` は旧版（退避）。**現行は [`main8.py`](main8.py)**。

```
Stock_app/
├── main8.py                      # 現行スクリーナー（Stage1 スコア + Stage2 AI）
├── common/{config,features,patterns,version,persona,market_calendar}.py # 共通（特徴量・スコア・型・版・営業日/通知層）
├── docs/                         # GitHub Pages 兼 出力
│   ├── index.html / journal.html # フロント
│   ├── strategy_params.json      # 単一情報源（バックテストが自動更新）
│   ├── history/                  # 日次データ（{date}.json / latest.json / meta.json / dates.json）
│   ├── recommendations.json      # AIおすすめ / recommendations_technical.json（技術のみ）
│   ├── picks/{date}.json         # 日次ピックのスナップショット（週次答え合わせ用）
│   ├── weekly/{week}.json        # 週次答え合わせ結果 / index.json / latest.json
│   ├── weekly.html               # 週次答え合わせページ
│   ├── ai_analysis/{date}.json   # AI応答キャッシュ / ai_strategy_latest.json（銘柄別最新）
│   └── earnings.json             # 決算接近の警告データ
├── data/{stocks.db,price_cache}  # DB・価格キャッシュ
├── back_tester/                  # バックテスト（下記 7章）＋ 週次答え合わせ
│   ├── backtest_rolling_walkforward.py
│   ├── apply_optimal_params.py
│   ├── research_signals.py      # 指標の分位研究
│   ├── research_patterns.py     # 型のイベント研究
│   ├── research_upside.py       # 右裾（大勝ち）研究（offline/cache/progress）
│   ├── validate_score.py        # スコアv2 vs v3 の高速検証
│   ├── weekly_review.py         # 週次答え合わせ（OCO・持ち越し採点）
│   └── results/
└── .github/workflows/            # daily_main8 / daily_main8_ai / run_walkforward / weekly_review
```

---

## 2. データの流れ

```mermaid
flowchart LR
  JPX[JPX銘柄リスト] --> SCAN[main8.py Stage1: スコア]
  SCAN --> POOL[スコア上位40]
  POOL --> AI[Gemini Stage2: 順位付け]
  AI --> REC[docs/recommendations.json]
  REC --> PICKS[docs/picks/{date}.json 日次スナップショット]
  SCAN --> HIST[docs/history/*.json]
  BT[back_tester 月次] -->|ガード付き| params[docs/strategy_params.json]
  PICKS --> WR[weekly_review.py 土曜]
  HIST --> WR
  WR --> WK[docs/weekly/*.json / weekly.html]
  params --> SCAN
  REC --> UI[index.html / journal.html]
  HIST --> UI
  WK --> UI
```

- **Stage1（無料・ローカル）**: 全銘柄の技術スコアを計算し、上位40を候補プールに。
- **Stage2（Gemini）**: プールを構造化データ＋ニュースで順位付け（`recommend`/`watch` 等）。画像は使わない。**`recommend` のみを推奨として提示**（無理に件数は埋めない）。
- **バックテスト（月次）**: スコア／エグジットを検証し、ガード通過分を `docs/strategy_params.json` へ自動反映。
- **週次答え合わせ（土曜）**: 日次スナップショット（`docs/picks`）と履歴から、その週に出した推奨・技術上位を採点し `docs/weekly/` と `weekly.html` を生成。

---

## 3. スコア（最重要）

**スコアv3: トレンド＋流動性（0〜100）** — [`common/features.py`](common/features.py) の `compute_technical_score`（配列版 `score_series_from_feat` をスクリーナー/バックテストで共有）。

| 成分 | 重み | 変換 |
| :--- | ---: | :--- |
| `sma200_slope`（200日線の20営業日変化率） | 30 | ÷0.10 して 0〜1（両期間で頑健） |
| `pos_52w`（52週高値からの位置 = 終値/252日高値） | 25 | そのまま 0〜1 |
| `liquidity`（5日平均売買代金） | 20 | `log10(avg_val)` を 10M〜10B円で 0〜1 |
| `dist_sma200`（200日線乖離） | 15 | +20%で満点、+40%超は減衰（行き過ぎ減点） |
| `ret_120d`（120日リターン） | 10 | +60%で満点、+120%超は減衰（行き過ぎ減点） |

- 各成分は 0〜1 にクランプして加算（NaN/負は0）。**トレンド＋流動性の絶対スコア**。
- **v3の根拠（右裾研究 2026-10）**: 5日の上位5期待値 +0.27%→+0.66%、大負け率 13.9%→8.5%。学習期(〜2024)/検証期(2025〜)の両方で改善（`back_tester/validate_score.py`）。
- **旧成分（日足GC・出来高増加率・週足トレンド）は研究で逆効果のため廃止**。

**経緯（Phase 0/1/2）**
- Phase 0: 旧スコアは「上位ほど上がる」関係を示せず、上位選択がランダムに劣後。成分では「200日線より上」以外の寄与が小さく、出来高急増・GC直後・週足上昇は**分位スプレッドがマイナス（逆効果）**。
- Phase 1: 候補指標を分位分析（[`research_signals.py`](back_tester/research_signals.py)）。**200日線の傾き・乖離・52週高値位置・120日リターン**が有力。
- Phase 2: 上記でスコアを再構成。**分位スプレッド +0.025% → +0.347%**、**Spearman 0.24 → 0.92**、上位分位 +0.16% / 下位分位 −0.19%。

---

## 4. スクリーナー（[`main8.py`](main8.py)）

- 全銘柄を一括スキャン。価格は増分キャッシュ（`data/price_cache`、**約400暦日**取得）。ファンダ（PER/PBR/ROE/配当）は yfinance `.info` から。
- 候補プール = スコア上位 `stage1_pool_max`（40）。
- **おすすめの並び**（`build_recommendations`）: **判定優先度 → スコア → AI順位 → 出来高増加率 → 流動性**。
  - **検証済みスコアを主軸**にし、AI順位は同スコア帯のタイブレーク（AIは補助）。判定優先度（`recommend`優先）のみAIで先頭に寄せる。
  - 判定優先度: `recommend`(0) → `watch`(1) → `neutral`(2) → `hold`(3) → `caution`(4) → `avoid`/`sell`(5) → AIなし(9)。
  - **AI実行時は `verdict=recommend` のみを「推奨」として採用**。件数は無理に埋めず**0件もあり得る**（上限 `ai.max_picks`、旧キー `weekly_top_picks` も後方互換）。
  - **価格レンジの第2推奨**: `price_filter` が有効なとき、全体プールとは別にレンジ内プールを作り、AIで別途順位付けして `picks_in_range` と `range.stocks`（全候補・順位順）を出力。フロントの「全体 / ◯円未満」トグルは、レンジ選択時に**レンジ内の全銘柄を表示**し、AI判定列はレンジAIに差し替える（評価済み銘柄のみ・参考）。並び順はレンジ表示でも選択中のソート（既定はスコア順）を尊重する（値がさ回避）。
  - **技術実行（AIなし）**はスコア上位を技術候補として `recommendations_technical.json` に出力（`verdict=technical_only`）。
  - **業種集中の上限**: `portfolio.max_per_sector`（既定2）を守り、同一業種は最大2銘柄まで採用。
- **エグジットは「ルール基本」**: 利確 = 価格×(1+`price_tiers.tp_pct`)、損切 = 価格 − `price_tiers.atr_sl_mult`×ATR14。**AIの tp/sl は `advice` に参照保持**（表示上はルール優先）。
- **高値掴み防止（エントリー判定）**: 25日線乖離・RSI14・5日リターン・寄付ギャップ・上ヒゲ等から過熱度（低/中/強/極）を算出し、`entry_type`（`breakout_chase`/`pullback_wait`/`probe_only`/`wait`）を決定。**上昇銘柄を除外せず、押し目ゾーン（5日線・ATR押し）を提示**して入口を調整する。AIが強気でも過熱が強い時の成行追いかけは `probe_only` へ自動格下げ（ルール安全網）。`pullback_wait` も `recommend` のまま推奨に残し、`entry_type` で区別する。
- **リスクベースの推奨株数**: `min(参考資金 × risk%, max_risk_per_trade_jpy) ÷ 損切幅`（`portfolio` セクション）。`probe_only` は `entry_guard.probe_qty_factor` で小口に縮小。
- **決算接近の警告**: スキャン時の `.info` から次回決算日を抽出（`earningsTimestampStart`、追加通信なし）→ `docs/earnings.json` とおすすめに `earnings_date`/`earnings_soon`。
- **地合い**: `1306.T`（TOPIX ETF）が200日線より上か（risk-on/off）を `meta.json.regime` に出力（**表示のみ・選定フィルタはOFF**）。
- **Discord通知**: AI実行時は「AI推奨（本日）」として `recommend` のみを送信。**0件の日は「本日はAI推奨はありません（様子見）＋総評」**を送信。通常実行時は「技術スコア ランキング」。利確/損切は価格帯別ルール値。
  - 送信先は環境変数 `DISCORD_WEBHOOK_URL`。**`daily_main8.yml`（通常）は同変数を設定していないため、実際に通知されるのは AI実行（`daily_main8_ai.yml`）のみ**。通常回はデータ更新が無ければ「株価データ変更なし」通知になる。
- フラグ: `--ai`（AI実行）/ `--force-ai`（当日キャッシュを無視して再実行）/ `--no-discord` / `--max-stocks`。

---

## 5. フロント

- [`docs/index.html`](docs/index.html): 統合スクリーナー。
  - 一覧の列: **No / 銘柄 / スコア / AI判定 / エントリー(＋過熱度) / 増加率 / 決算 / 現在値 / 割安度 / PER / 利回り / PBR / ROE**。エントリーは `ctx`＋`entry_guard` からフロントで全銘柄ぶん算出（`common/features.compute_entry_plan` と同式）。**AI判定列**は最新バッチ=判定＋順位、**過去バッチ=薄表示＋日付**（例: 様子見 (09-20)）、AIなし=`—`（名前列のAIバッジは廃止）。**列見出しクリックでソート（昇順⇄降順トグル、▲▼表示）**、上部プルダウンと同期。**AI判定フィルタ（最新バッチのみ対象: すべて/推奨のみ/中立以上/要注意・回避を除外/AI分析済みのみ。レンジ表示中はレンジAIのみ対象）**。スマホでは二次列（現在値/割安度/PER/利回り/PBR/ROE）を自動非表示（`d-none d-md/lg-table-cell`）。銘柄列は横スクロール時に固定（sticky）。
  - 一覧バッジ（銘柄セル）: GCバッジと**過熱警戒バッジ（`strategy_params.warnings` 由来）**のみ。AI判定・順位は**AI判定列**へ移動（過去バッチは薄表示＋日付）。`excluded` 銘柄は非表示。**旧バックテストの固定PFバッジ（最高期待値/低位初動/中位ブレイク等）は、現行検証（GC・出来高は逆効果）と矛盾するため廃止**（プリセットボタンのPF表記・価格帯の「実証」文言も整理）。
  - **推奨0件バナー**: `recommendations.json` が空のとき「本日のAI推奨（recommend）はありません」を表示。
  - ヘッダ: **地合い risk-on/off** と **推奨ポートフォリオ（最大N銘柄・1取引リスク%）**。
  - デフォルト並び替え: **総合スコア順**（スコア→出来高増加率→5日平均代金）。「AI判定順」「エントリー判定順」「決算が近い順」「AI推奨順」も選択可。
  - 銘柄モーダル: 銘柄詳細（**決算日**・**需給/水準: サポート20日/レジスタンス20日/ATR14(円・%)/52週高値位置/200日線乖離/レンジ位置**・**過熱警戒バッジ**）＋**価格帯別ルールの利確/損切（ATR損切。利確=赤・損切=青）**＋**推奨株数**＋決算警告。AI戦略は**参考情報（売買指示には未採用）**と明示。AI判定が注意/回避/様子見のときは**「注意の理由」コールアウト**を表示し、バッジにも理由ツールチップを付与。「最新AI実行」ボタンは**常時有効**（プロンプトをコピーしてGeminiへ）。モーダル内の順序は**検証済み（基本情報/需給・水準/モメンタム/エントリー判定/推奨ポジション/スイング戦略）→ AI参考（下部）→ ファンダ**とし、AIは補助として後ろに配置。
- [`docs/guide.html`](docs/guide.html): **はじめての人向け見方ガイド**。一覧・バッジ・並び替え・モーダル（決算日/需給水準/エントリー判定）・用語集・注意を平易に解説。index.html / journal.html のヘッダからリンク。
- [`docs/journal.html`](docs/journal.html): 取引記録。**銘柄名クリックで index と同じモーダル**を表示（決算日・需給水準・過熱警戒も同様）。`strategy/active.json`・`strategy_params`・`recommendations`・`earnings`・`meta` を読み込み、**保有中ポジションは作戦台帳（通知最新）の OCO（小数呼値対応）と最大保有期限（`max_hold_until`）に自動連動**（✏️で手動変更した銘柄のみ手動優先、`台帳値に戻す` ボタン付き）。台帳外銘柄は `strategy_params.json` の価格帯別ルール（利確・ATR損切・最大保有営業日 40日/20日、500円未満は低位帯フォールバック）を適用。
- [`docs/weekend.html`](docs/weekend.html): **作戦ノート**。`docs/weekend/index.json` と `docs/weekend/{date}.json` を読み、起動したタイミングの分析・作戦・リスク管理をスマホ向けに表示。最重要4項目（3行まとめ/保有とリスク/作戦/候補と注文）を初期展開、その他はアコーディオン折りたたみ＋「すべて開く/要点のみに戻す」切替対応。opencode の `/strategy-note` で最新の取引履歴と市場データから生成する。公開ページのため、保有数量・損益額・口座情報は載せない。
- [`docs/strategy.html`](docs/strategy.html): **今日の作戦**。`docs/strategy/active.json`（台帳）・`status.json`（現在状態）・`events.json`（履歴）を読み、最上部の結論ステータスバナー、現在値・損切・利確のレンジゲージ付き銘柄カード、地合い4指標カードを表示し、詳細表・見送り・ルール・履歴は折りたたみ（`<details>`）に整理。引け後（17:17 / 20:17 JST）の自動チェックおよび必要時の手動チェックで `tools/check_strategy_plan.py` が判定し、状態変化をDiscord通知する（平日60分間隔の自動スケジュールは2026-11-15の効果測定により停止し、日中は証券会社OCO＋手動チェックに集約）。**この監視は分析用ではなく執行の見張り番**（作戦ノート生成には使わない）。公開ページのため、保有数量・損益額は載せない。
- [`docs/ops.html`](docs/ops.html): **運用マニュアル**。裏で自動で動くこと（ワークフロー・時刻・出力・失敗時）と、自分が手動でやること（朝のOCO確認・売買後の台帳更新・夜/週末の作戦ノート・データ更新・月次確認）を1ページに整理。画面の役割分担（要約/実行/記録）、通知の意味、制約（Actions遅延・通知が来ない≠安全）、ファイル早見表、Q&A、用語集。冒頭に**「どのページをいつ見るか」早見表**。8ページすべてからリンク。
- **ヘッダーの共通化**: 8ページのナビを **スクリーナー / 今日の作戦 / 取引記録 / 振り返り / 作戦ノート / その他（AIの学び・見方ガイド・運用マニュアル）** に統一。今日の作戦の「手動チェック」「データ更新（AI）」「再読み込み」は**「操作」**にまとめた（JS不要の `<details>`）。
- **推奨の母集団トグル**: index.html のスイング画面に「全体 / ◯円未満（`price_filter`）」トグル。レンジ選択時は `recommendations.json` の `range.min_price/max_price` に入る**全銘柄を表示**し、AI判定列は `range.stocks` のレンジAIに差し替える（評価済みのみ・参考。`currentAI`/`aiVerdictPriority` を表示中母集団に応じて切替）。**並び順は全体/レンジとも選択中の `sortKey` を常に優先**し、AI順位で固定しない（既定はスコア順）。全体選択時は従来どおり `ai_strategy_latest.json`。
- 旧 `main7.html` / `index_main6_backup.html` は退避。

---

## 6. AI 連携（現状仕様）

**プロバイダ / 認証**
- `ai.provider` で切替: `"gemini"`（既定） / `"deepseek"`。実装は `_call_gemini`（`main8.py`） / `_call_deepseek`。
- 環境変数: `GEMINI_API_KEY` / `DEEPSEEK_API_KEY`。**GitHub Actions の env に渡す**（`daily_main8_ai.yml` は両方を設定済み）。
- **現在の既定: `provider=deepseek`, `model=deepseek-flash`（DeepSeek-V4.1-Flash。JSON出力/Vision対応、最大出力384K）**。Gemini運用に戻す場合は `provider=gemini`, `model=gemini-3.6-flash`（フォールバック `gemini-3.1-pro-preview`）。※Geminiは当環境で503/429（混雑・無料枠超過）が続いたため DeepSeek を既定化。
- リトライ: 5xx は最大5回（指数バックオフ）、**課金クォータ 429 は即スキップ**。JSON解析失敗時は再試行。応答が得られなければ `retry_candidates` 件に絞って再試行。

**入力（Stage1候補 → プロンプト）**
- 候補 = スコア上位 `max_calls_per_run`（40）。プロンプトには技術（乖離/RSI/ATR/需給/エントリー判定/過熱）＋ファンダ＋決算＋**ニュース**を注入。
- **型コンテキスト（2026-10-18〜 / 2026-11-22更新）**: 候補レコードに `pattern_summary`（直近3日以内の GC(20,60)/DC(5,25)/DC(20,60)/ダブルボトム/レンジ/カップ/フラッグ）を付与し、プロンプトに `型:` 行を注入。システムプロンプトには**過去検証メモ**と**過熱度別エントリー指針（過熱度 low では反射的に深い押し目待ちにせず成行/浅い押し目を優先、moderate/strong/extreme では押し目・打診・見送りを徹底）**を記載。`PROMPT_VERSION=2026-11-22-1`。週次プランのシステムプロンプトにも同じ検証知見と3,000円以下レンジ推奨の組込みルールを反映。
- **ニュース**: `ai.news_source`（`gnews`=Google News RSS（既定）/ `yfinance` / `hybrid`）、`ai.news_days`（14）、`ai.news_max`（5）。企業名検索→直近N日→重複除去。※日本株の yfinance `.news` はほぼ空（PoC: 5銘柄すべて0件）。プロンプトの「ニュース」欄には先頭3件を注入。
- 画像は渡さない（テキストのみ）。

**出力（件数制限でJSON切れ防止・案2）**
- `ai.max_output_stocks`（15）: **stocks配列は「上位15銘柄程度＋verdict=recommendの全件」のみ**返させる（全候補を返さない）。これで出力トークン超過によるJSON切れを回避。
- `verdict` は `recommend/watch/neutral/caution/avoid`。`entry_type`（`breakout_chase`/`pullback_wait`/`probe_only`/`wait`）。`reason`等は各60文字以内。
- 応答の `code` を文字列正規化して候補プールと突合（`sanitize_ai_map`）。

**保存・裏取り**
- `ai_analysis/{date}.json`（生キャッシュ）＋ `ai_analysis/{date}_grounding.json`（Gemini Google Search Grounding の裏取り結果キャッシュ）＋ `ai_strategy_latest.json`（銘柄別最新）。
- **Gemini Google Search Grounding（実装済み・2026-11-22 4人合議制へ拡張）**: `ai.grounding_enabled=true`（既定 `gemini-3-flash-preview`、上位 `grounding_max_stocks=10` 件、`earnings_block_days=7` 日）。`tools:[{"google_search":{}}]` を使い、4人の専門家（材料精査・需給織り込み・悪魔の代弁者・委員長）の合議で材料の質（`catalyst_quality`）と織り込み度（`priced_in_risk`）を判定。決算接近・`veto`/`reject`・`priced_in` を `recommend` から自動除外する（バランス型）。

**検討中（未実装）**
- **AI有界オーバーレイ**（総合=S+Δ、Δ∈{−10..+10}）: 設計済み・未実装。

---

## 7. バックテスト & 自動反映（[`back_tester/`](back_tester/)）

- [`backtest_rolling_walkforward.py`](back_tester/backtest_rolling_walkforward.py): スクリーナーと**同一スコア式**のウォークフォワード（学習12ヶ月/検証3ヶ月/スライド3ヶ月）。
  - エントリー: スコア上位K（既定5）を翌日寄り。エグジット: 固定TP/SL vs ATRトレーリング。**株価帯別に最適化**。
  - **選定エッジ検証**: `quantile_analysis` / `selection_comparison` / `weight_ablation` / `atr_trail_worst_trades` / `regime_effect` / `position_sizing_effect` / **`entry_style_comparison`（成行 vs 押し目指値・高値掴み回避の検証）**。
  - 出力: `results/backtest_walkforward_result.json`（上記キー含む）・`.csv`・`backtest_tier_exit.csv`・`_report.md`。
- [`research_signals.py`](back_tester/research_signals.py): 候補指標（トレンド系＋**過熱系 `ret_5d` / `dist_sma5` / `rsi14` / `gap_pct` / `run_up_days`**・業種相対強度 `sector_rs_20d`）の分位スプレッド研究 → `results/research_signals.json/.csv`。
- [`research_patterns.py`](back_tester/research_patterns.py): 型（GC/DC/ダブルボトム/レンジ/三角/フラッグ/カップ/HH-HL/押し目）のイベントスタディ。保有 {5,10,20,60}日・ベースライン/TOPIX超過・定義感度 → `results/research_patterns.*`。
- [`research_upside.py`](back_tester/research_upside.py): **右裾（大勝ち）捕捉**の指標研究。上位K（1/3/5）期待値・大勝ちリフト・大負け率。**オフライン既定・進捗バー・ディスクキャッシュ・`--max-minutes`** → `results/research_upside.*`。
- [`validate_score.py`](back_tester/validate_score.py): スコアv2 vs v3 の高速比較（`research_upside` キャッシュ使用）。5日/20日の期待値・スプレッド・大負けを比較。
- [`apply_optimal_params.py`](back_tester/apply_optimal_params.py): 結果を**ガード付き**で `docs/strategy_params.json` の `signals`・`price_tiers`・**`entry_guard`（過熱度別の押し目深さ/待機日数）** に反映。
  - ガード: 最低100件 / OOS PF≧1.15 / 期待値>0 / 年率>ベンチマーク / DD≦50% / （signals）近傍安定性 / 前回比劣化なし。
- [`run_walkforward.yml`](.github/workflows/run_walkforward.yml): **毎月 第1土曜 21:00 JST**。バックテスト→ガード反映→`docs/strategy_params.json` と `results/` をコミット（**手動同期不要**）。

### 週次答え合わせ（[`weekly_review.py`](back_tester/weekly_review.py)）
日々の**実運用で提示した推奨・技術上位**を、1週間（月〜金）単位で実際の値動きと突き合わせて採点する（既存の月次バックテストとは**並行・補完**。置換ではない）。
- 入力: `docs/picks/{date}.json`（main8 が保存する日次スナップショット。無い日は `docs/history` と `docs/ai_analysis` から**復元**）。
- 評価ルール（主指標＝実行ルール／OCO）: エントリーは **`entry_plan` 通り**（翌営業日寄成 or 押し目指値、未到達は見送り）→ 約定直後に **OCO（利確=指値／損切=逆指値）** を置き到達で決済。同日両到達は損切優先。未到達は**最大保有日数（7/14/20営業日）の引け**。コストは手数料0.05%＋スリッページ0.1%。ベンチマークは `1306.T`。**参考**として「約定週の金曜11:30手仕舞い」も併記（短期メトリクス）。
- **未確定（pending）と持ち越し**: OCOは最大20営業日保有するため直近週は未確定が多くなる。毎回**直近5週を再採点**（`carryover_weeks=5`）して確定させる。
- 出力指標: 約定率・勝率・平均/中央リターン（OCO）・TOPIX超過・`rank↔return` の Spearman・上位/下位スプレッド・`recommend` vs `watch`・`entry_type`／過熱度／業種別の実績・**上位N件だけ買った場合（既定 1/3/5）**・**見送り（押し目未到達）を成行追随した場合の機会損失/回避**・**参考（金曜11:30）**・「今週の気づき」。
- **還元（Phase B 実装済み）**: 直近N週の実績から**過熱度別のスコア補正**を計算し `docs/strategy_params.json` の `weekly_feedback` に反映。`main8.py` が並び順（`score + delta`）に反映する。**縮小推定（n/(n+k)）＋上限クランプ（±3）＋最低サンプル（8件/群）**で過学習を防止。サンプルが偏る（例: 過熱度が「低」ばかり）間は補正0で観測のみ。
- 出力: `docs/weekly/{YYYY-Www}.json`・`latest.json`・`index.json`・`feedback.json`・`plan.json`・`docs/weekly.html`・`results/weekly_review_{week}.md`。
- **来週の作戦（AI深掘り）**: 金曜時点の最新候補を毎日のAIより深掘りし、`top_pick`・補欠・回避・入口/OCO・シナリオ・リスクを生成 → `docs/weekly/plan.json`。`weekly.html` 最下段に表示。ペルソナ（`common/persona.py`）を日次AIと共通で前置。失敗時は実績ベースのテンプレ作戦にフォールバック（`plan_enabled` / `plan_candidates` / `--no-plan`）。
- **容量対策**: `main8.py` が古い `docs/history/{date}.json(/.gz)` を `history_keep_days`（既定90日）で削除。**日別履歴はgzip（`.json.gz`）で保存**（JSON比 約15%、`.git`/Pagesの増加を約85%削減）。書き込み時に解凍検証し、失敗時は平文 `.json` にフォールバック。**読み手（フロント／週次）は `.json.gz` 優先＋`.json` フォールバック**。`data/stocks.db` はコミット停止（`.gitignore`・Actionsキャッシュ運用）。
- **持ち越し採点（`carryover_weeks=5`）**: 金曜シグナルは翌週に約定し、OCOは最大20営業日保有するため、土曜時点では未確定（pending）になり得る。毎回**直近5週を再採点**して確定させる（取りこぼし防止。各週レポートは自己完結で二重計上なし）。
- 非営業日（土日祝・取引所休場）は集計から除外。`main8.py` 側も JPX 取引所カレンダーでスキップ。
- 注記: 本採点は**機械的な答え合わせ**であり、特定日の売買を強制するものではない（実行は資金・時間に合わせて調整）。
- [`weekly_review.yml`](.github/workflows/weekly_review.yml): **毎週 土曜 09:00 JST**（`workflow_dispatch` で週指定・全週遡及も可）。
- **段階**: 並び順の校正（Phase B・実装済み）→ 4週＆十分な取引が貯まったら `entry_guard` 等（Phase C）を検討。

### 直近の検証所見（2022-01〜2026-09）
- **保有期間の比較（2026-10-24 追加）**: 月次バックテストに `holding_period_effect` を追加。利確/損切/ATRを固定し、保有期間だけを **5 / 10 / 20 / 40 / 60営業日**に変えて、件数・勝率・PF・期待値・年率・最大DD・最大負けを比較する（結果は `holding_period_effect` とMarkdownレポート）。**設定は自動で変えない**（表を見て手動で判断）。
- **スコアv3（2026-10）**: 5日 上位5期待値 **+0.27% → +0.66%**、大負け率 **13.9% → 8.5%**。20日 **1.27% → 3.23%**、大負け **13.2% → 5.2%**。学習期(〜2024)/検証期(2025〜)の両方で改善（`validate_score.py`）。
- **右裾研究（2026-10）**: 大勝ちリフトと期待値は別物。`atr_pct` はリフト3.2xだが期待値マイナス（両裾）、`sma200_slope` は両期間プラス、`log_avg_val`（流動性）も頑健。`dist_sma200`/`ret_120d` は2025年以降に符号反転。型（GC/DB/フラッグ等）はリフト<1。
- **型研究（2026-10）**: ダブルボトム・GC(20,60)・フラッグは平均で逆効果、DC直後・カップ・押し目継続は相対的に良好。定義感度でもダブルボトム/フラッグは一貫マイナス。
- 旧Phase 2スコア: 分位スプレッド **+0.347%** / Spearman **0.92**（上位分位 +0.16% / 下位分位 −0.19%）。
- 選定比較: 上位 PF 1.04 / 年率 +16.2% / DD 35.1%、ランダム PF 1.14、下位 PF 0.88（**上位>下位は明確、PFではランダムと同等**）。
- **同時保有数**: 本期間は **4銘柄が最良**（年率 +37.6% / DD 31.9%）。ただし単一経路のため**既定ガイドは5のまま**。
- **地合いフィルタは不採用**: 指数MA・breadth いずれも年率を下げDDを悪化。既定OFF、`regime_effect` で毎回計測。
- **業種相対強度は不採用**: `sector_rs_20d`（同業種平均からの20日リターン超過）は分位スプレッド **−0.162%** / Spearman **−0.139** / プラス期間率 0.286 とマイナス（2026-09-20 検証）。スコアに採用しない。

---

## 8. 主要パラメータ（[`docs/strategy_params.json`](docs/strategy_params.json)）

- `score_weights`: `{pos_52w:25, dist_sma200:15, sma200_slope:30, ret_120d:10, liquidity:20}`（v3）
- `price_tiers`: 価格帯ごとの `tp_pct` / `sl_pct` / `max_hold_days` / `atr_sl_mult`（バックテストが自動更新。2026-11-14の月次更新で `low` / `mid_low` は `max_hold_days: 40`）
- `portfolio`: `{max_positions:3, max_per_sector:1, risk_per_trade_pct:0.8, max_risk_per_trade_jpy:5000, reference_capital_jpy:600000, min_lot:100, odd_lot_allowed:false, max_position_pct:20}`（100株単元株＋OCO運用に統一。`odd_lot_allowed=false` 時は推奨株数を `min_lot` 刻みとし、100株買えない銘柄は `suggested_qty=0`＝「100株枠外（参考）」扱い）
- `price_filter`: `{enabled:true, min_price:0, max_price:1200}`。**口座適合枠（100株単位・参考資金60万円の20%＝12万円以内）の第2母集団**。全体推奨（無制限・市場全体の主役把握用）とは別に、1,200円以下だけを母集団としてAIが順位付けし、`recommendations.json` の `picks_in_range` に作戦台帳へそのまま採用できる候補を出力する。フロントはレンジ選択時、**価格レンジ内の全銘柄を表示し、AI判定列はレンジAI（評価済みのみ・参考）に差し替える**。並び順は選択中のソートを尊重（既定はスコア順）。CLI `--min-price`/`--max-price` で上書き可（指定時は有効化）。
- `signals`: gc_window 等（新スコアでは未使用。出力互換のため保持）
- `warnings`: 低位/中位の出来高4倍超に加え、**価格帯非依存の過熱警告**（`overheat_sma25`/`overheat_rsi`/`overheat_ret5`/`overheat_gap`/`reject_upper_shadow`/`blowoff_combo`）
- `entry_guard`: 過熱判定と押し目算出の閾値（`dist_sma25_moderate/strong/extreme`・`rsi_watch/hot`・`ret5_watch/hot`・`pullback_atr_shallow/deep`・`pullback_wait_days`（moderate用）・`probe_wait_days`（high=strong+extreme用）・`probe_qty_factor`）。押し目深さ/待機日数はバックテストの成行比較で**過熱度別に**更新されうる。
- `ai`: `{enabled, provider:deepseek, model:deepseek-flash, stage1_pool_max:40, max_picks:5, max_calls_per_run:40, retry_candidates:15, max_output_stocks:15, news_source:gnews, news_days:14, news_max:5, ...}`（`max_picks`＝表示する推奨の最大件数。`max_output_stocks`＝AIが返すstocks配列の上限目安。`stage1_pool_min` は定義のみで**未使用**）
- `weekly_review`: `{enabled:true, exit_weekday:4, exit_time:"11:30", fee_rate:0.0005, slippage_rate:0.001, benchmark_ticker:"1306.T", carryover_weeks:5, top_n_review:[1,3,5], plan_enabled:true, plan_candidates:15, feedback_enabled:true, feedback_window_weeks:6, feedback_min_weeks:3, feedback_min_group_trades:8, feedback_shrinkage_k:10.0, feedback_max_delta:3.0}`（週次答え合わせの採点・還元ルール。主指標はOCO＝実行ルール、`exit_time` は参考の金曜手仕舞い）
- `history_keep_days`: 90（`docs/history` の保持日数。超過分は `main8.py` が削除）
- `weekly_feedback`: 週次レビューが自動更新する**実績ベースのスコア補正**（`{enabled, window_weeks, n_filled, baseline_avg_pct, overheat_delta:{low/moderate/strong/extreme}, overheat_stats, note}`）。`main8.py` は `enabled=true` のとき `score + overheat_delta` で並び順を補正する（縮小推定・上限±3）。

---

## 9. 出力ファイル

- `docs/history/{date}.json.gz` / `latest.json.gz`: 全銘柄レコード（スコア付き、gzip）。読み手は `.json` にフォールバック（移行期・旧ファイル対応）。
- `docs/history/dates.json` / `meta.json`: 日付一覧 / データ鮮度メタ（小さいので平文）。`meta.json` には `score_version` / `experiment_id` を記録。
- `docs/recommendations.json`（AI時）/ `recommendations_technical.json`（技術のみ）: `{regime, portfolio_guide, picks[], picks_in_range[], range, score_version, experiment_id}`。
- `docs/picks/{date}.json`: 日次スナップショット。`source`（ai/technical）・`score_version`・`experiment_id`・`pattern_summary`（pool）を保持。週次答え合わせはこのタグを各取引へ引き継ぐ。
  - `picks[]`: 全体母集団（無制限）の推奨。`picks_in_range[]`: 価格レンジ母集団（`price_filter`）内の推奨。`range`: `{enabled, min_price, max_price, count, overall, date, stocks[]}`。`stocks[]` は**レンジAIが返した全候補**（`{code,rank,verdict,entry_type,reason}` の順位順。フロントのレンジ表示で「推奨＋様子見」を確実性順に出すため）。AIは母集団ごとに1回ずつ呼ぶ（全体=`ai_analysis/{date}.json` / レンジ=`ai_analysis/{date}_range.json`）。
  - `picks[]`（`picks_in_range[]` も同形）の各要素: `code,name,price,score,verdict,rank,tp_price,sl_price,ai_tp_price,ai_sl_price,atr_sl_mult,stop_distance,suggested_qty,trailing_plan,earnings_date,earnings_soon,entry_type,entry_type_label,entry_zone_low,entry_zone_high,overheat_level,overheat_flags,rsi14,dist_sma5_pct,dist_sma25_pct,pos_52w,run_up_days,gap_pct,atr_pct,pattern_summary,...`
- `docs/earnings.json`: `{date, horizon_days:14, items:{code:{date,days_until,soon}}}`。
- `docs/ai_analysis/{date}.json`（全体母集団）/ `{date}_range.json`（価格レンジ母集団） / `ai_strategy_latest.json`。
- `docs/picks/{date}.json`: 日次ピックのスナップショット（`source`, `picks[]`, `pool[]`, `ai_stocks[]`）。週次答え合わせとAI校正の入力。
- `docs/weekly/{YYYY-Www}.json` / `latest.json` / `index.json`: 週次答え合わせの結果（`summary` / `trades[]` / `ranking` / `ai_calibration` / `top_n` / `breakdown` / `notes` / `feedback` / `next_week_plan`（最新週のみ））。
- `docs/weekly/feedback.json`: 実績ベースのスコア補正の根拠。`docs/weekly/plan.json`: 来週の作戦（AI深掘り）。
- `data/stocks.db`（ファンダ・履歴キャッシュ）。

---

## 10. 実行方法（クイック）

```bash
# スクリーナー（技術のみ）
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with openpyxl --with xlrd --with pandas_market_calendars python main8.py

# スクリーナー（AI分析）
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with openpyxl --with xlrd --with pandas_market_calendars python main8.py --ai

# AIを強制再分析
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with openpyxl --with xlrd --with pandas_market_calendars python main8.py --ai --force-ai

# バックテスト
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with openpyxl --with xlrd python back_tester/backtest_rolling_walkforward.py

# 週次答え合わせ（直近の完了週）
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with pandas_market_calendars python back_tester/weekly_review.py

# 週次答え合わせ（対象週指定 / 全週遡及）
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with pandas_market_calendars python back_tester/weekly_review.py --week 2026-W39
uv run --no-project --python 3.11 --with pandas --with numpy --with requests --with yfinance --with pandas_market_calendars python back_tester/weekly_review.py --all

# 中核ロジックの最小自動テスト（16件・オフライン可）
uv run --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v
```

- ワークフロー実行時は、**どのワークフローを実行するか宣言してから**実行する（`AGENTS.md`）。
- 作戦ノート: opencode の `/strategy-note` で、最新の `tradehistory(JP)_*.csv` と市場データから `docs/weekend/` に生成（補助: `tools/prepare_strategy_note.py`、Windows代替: `tools/prepare_strategy_note.ps1`）。他のハーネスは `prompts/strategy_note.md` を使う。
- **作戦の作り直し判定**: `tools/plan_staleness.py` が「直近の確定終値（15:30前は前営業日）」と「取引履歴の最終約定日」で判定する。`0 FRESH` なら**上書きしない**、`4 PARTIAL`（当日の途中データ）なら**作らない**、`2 STALE_PRICE`／`3 STALE_TRADES` のときだけ更新する。`/strategy-note` はこの判定から始まる。
- **確定終値の扱い**: `main8.py` の対象日は**15:30より前なら前営業日**（`get_target_date_str`）。日中に走っても当日の途中の足を確定値として保存しない。現在値が必要な場面は `check_strategy_plan.py`（yfinance）を使う。
- **地合い・セクターの広がりは全銘柄で計算**（`excluded`＝週足下向きを除かない）。除いてから測ると上昇中の銘柄だけを集めることになり数値が上振れする（銀行が2銘柄になる等）。**10銘柄未満は参考外**とし、`sector_ok` は条件NGにする。表示は「買いやすい（リスクオン）」「慎重に（リスクオフ）」。**リスクオンは危険ではない**。
- **DDブレーキ（精神に頼らない停止）**: 資産が直近ピークから**-10%で新規停止**、**-15%で全現金化**。再開はピーク回復後、または2週間後に地合いが「買いやすい」へ戻ってから（再開時は半分のサイズ）。**1取引リスクは5,000円（0.8%）まで**。銘柄数は**3固定**（資金60〜90万のため。検証では3銘柄は弱いが、分散より資金制約を優先し、サイズとDDブレーキで抑える）。
- **セクター色（業種の強さ）**: 業種ごとに**緑（25日線上50%以上）/ 黄（30〜50%）/ 赤（30%未満）**を**全銘柄**で計算し、**赤はAI推奨から外す**（様子見には残す）。色はテクニカルだけで決め、ニュースは使わない。`docs/sector_colors.json` に保存し、スクリーナー・今日の作戦に表示。**閾値の見直しは 2026-12-19**（`strategy_params.json` の `sector_color.review_after`。過ぎると main8 と週次Discordが警告）。
- 作戦台帳: `docs/strategy/active.json`。トリガーは `tools/check_strategy_plan.py` が `--mode intraday|eod` で判定し、`docs/strategy/status.json` / `events.json` を更新。ワークフロー: `daily_main8.yml`（17時台 EOD）/ `daily_main8_ai.yml`（AI実行後 EOD）/ `plan_check_intraday.yml`（日中・手動実行のみ）。**日中の自動60分監視は2026-11-15の効果測定（10/25以降の日中発火0件・Actions遅延中央値100分）により停止（案C）し、日中は証券会社OCO＋必要時の手動実行に集約**。
- 運用手順の一覧: [`docs/ops.html`](docs/ops.html)（自動／手動の切り分け・時刻表・Q&A）。
- データ鮮度: 作戦ノート作成前に `tools/refresh_data_if_stale.py --refresh`。平日の夜は当日、週末は直近の金曜を期待日として、履歴・AIが古ければ `main8.py` で価格・スコア・AIをまとめて更新する。AIキーがない場合はテクニカルのみ。スマホからは `refresh_data_ai.yml`（手動データ更新）を実行。
- ワークフロー: `daily_main8.yml`（平日5回）/ `daily_main8_ai.yml`（20:17 JST）/ `run_walkforward.yml`（月次）/ `weekly_review.yml`（土曜09:00）/ `plan_check_intraday.yml`（日中・手動実行）/ `refresh_data_ai.yml`（手動データ更新）/ `notify_plan_update.yml`（作戦台帳の更新をDiscord通知）。
- **Discord通知**: ①AI推奨（AI実行後） ②作戦トリガー（状態変化のみ） ③**作戦更新**（`active.json` のpush時・更新のたび） ④**週次振り返り**（土曜の答え合わせ後、最新週の1通）。
- **非営業日スキップ**: `main8.py` は JPX 取引所カレンダー（`pandas_market_calendars`）で**土日祝・取引所休場を判定してスキップ**。週次レビューもベンチマークの実営業日で非営業日のシグナルを除外する。カレンダー未導入時は安全側（営業日扱い）にフォールバック。

---

## 11. 今後のバックログ・既知の制約

> 実際に今回進める1フェーズは [`docs/PLAN.md`](docs/PLAN.md) で管理します。以下は中長期の候補一覧と既知の制約です。

**中長期バックログ（未着手・継続観測）**
- **v3の実運用観測（継続中）**: `score_version = v3-research_upside-2026-10-18` を4〜8週間の週次答え合わせで観測中。1週間の結果で良し悪しを決めない。
- **セクター色の閾値見直し（2026-12-19 以降）**: `strategy_params.json` の `sector_color`（緑50%／黄30%）を `docs/sector_colors.json` と `docs/picks` の実績で検証する。**それまでは閾値を変えない**（過ぎると main8 実行時と週次Discordで警告）。
- **パターンオーバーレイ（未実装）**: DC/GC/DB/フラッグの小さな並び順補正を、ウォークフォワードでOOS検証してから `strategy_params` へ。
- **AI有界オーバーレイ（総合=S+Δ）**: 設計は確定（Δ∈{−10..+10}、根拠必須、`docs/ai_overlay/{date}.json` ログ＋校正）。**未実装**。
- **エグジット係数・同時保有数・セグメント検証の拡張**: ATR損切／トレーリング／部分利確の区分別最適化、同時保有数の頑健性検証、業種・相場レジーム・決算日除外の検証、スコアのランダム対比優位性向上。
- **ジャーナルのサーバー側永続化＋エントリー時特徴量スナップショット**（現状 localStorage）。

**既知の制約**
- **画像入力なし**: AIはチャート画像を見ない（OHLC由来の数値で近似）。
- **決算日データ**: yfinance 由来で一部古い。**未来の決算日が取れた場合のみ**警告。
- **ライブニュース**: 既定は **Google News RSS**（企業名クエリ・直近N日）。yfinance `.news` は日本株でほぼ空のためフォールバック扱い。RSSは見出しのみで**リンクはGoogleリダイレクト**、古い記事混在に注意（期間フィルタ済み）。Google News RSS は非公式・SLA無し。
- **Gemini Google Search Grounding の制約**: Stage 2.5・週次プラン・自律ブリーフィングで稼働中。無料枠上限・クォータ（429）およびフロント表示時の Search Suggestions 表示要件に留意（現在はJSONキャッシュ＋Discord通知で二段構成運用）。
- **サバイバーシップバイアス / 多重検定**: バックテスト結果はやや楽に出る／偶然の好成績に注意。ガードで緩和。
- **プリセットは未検証**: index.html の「3大実証厳選」等の PF 値は削除済みの旧バックテスト由来（UI上「⚠未検証」表示）。
- **ポートフォリオ指標は実現損益ベース**（保有时価評価なし）。
- **Python**: ローカルは `uv run --no-project --python 3.11 ...`（システムPython未導入）。

---

> 過去の完了フェーズおよび 2026-10 以前の主要な変更履歴（旧 §12）は [`docs/PLAN_ARCHIVE.md`](docs/PLAN_ARCHIVE.md) へ退避しました。日付付き詳細は [`CHANGELOG.md`](CHANGELOG.md) を参照してください。
