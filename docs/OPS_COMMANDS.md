# OPS_COMMANDS.md（運用・同期・ワークフロー手順書）

> このファイルは、[`AGENTS.md`](../AGENTS.md) から切り出した**必要なときだけ読む詳細手順書**です。
> 通常の開発セッションでは読み込む必要はありません。データ同期・GitHub Actions 起動・作戦ノート／作戦台帳の更新を行うときだけ参照してください。
> 画面から見た全体の運用マップは [`docs/ops.html`](ops.html) を参照してください。

---

## 1. 最新データへの同期手順

`main` は GitHub Actions の bot が平日に自動で更新するため、分析や最新データ確認の前に同期します。

### 同期する場面
- 推奨・答え合わせ・相場・銘柄・トレード・保有・損益を見るとき
- `docs/recommendations.json`、`docs/picks/`、`docs/history/`、`docs/ai_analysis/`、`docs/weekly/`、`docs/ai_strategy_latest.json` など、bot が作るファイルを見るとき
- GitHub Actions の結果や生成物を調べるとき

### 同期しなくてよい場面
- ローカルだけで完結するコード編集・リファクタ・テスト追加（最新データが不要なもの）

### 手順
1. `git fetch origin main`
2. `git status --porcelain` で未コミット変更を確認
3. `docs/` に未コミット変更があるときは、pull せずに報告して確認を取る
4. `docs/` 以外だけなら `git pull --rebase --autostash origin main`
5. 同期後、`docs/recommendations.json` の `date` / `generated_at` と `docs/history/dates.json` の先頭を確認し、**どの時点のデータか**を最初に伝える
6. 競合やネットワーク失敗時は、分析を続けずに状態を報告
7. Plan Mode（読み取り専用）中は pull できないので、承認を得てから実行

---

## 2. ワークフロー実行と push

`gh` CLI はありません。Windows の資格情報マネージャーに保存済みの GitHub 資格情報（`git:https://github.com` / ユーザー `mrkm3845-web`）を使います。`git push` も、GitHub REST API の `workflow_dispatch` も、この資格情報で通ります。

### 実行前に
- **どのワークフローを実行するかを日本語で宣言**してから実行する（ユーザー確認は不要）。
- ワークフローは `main` の最新コミットで走るため、コード変更がある場合は**先に push してから**起動する。

### トークン取得（PowerShell）

```powershell
$cred  = ("protocol=https`nhost=github.com`n`n" | git credential fill) 2>$null
$token = ($cred | Select-String '^password=' | ForEach-Object { $_.Line.Substring(9) })
$headers = @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json"; "X-GitHub-Api-Version" = "2022-11-28" }
```

### ワークフローを起動する（`204` が返れば成功）

```powershell
Invoke-WebRequest -Method Post `
  -Uri "https://api.github.com/repos/mrkm3845-web/Stock_app/actions/workflows/<ワークフロー>.yml/dispatches" `
  -Headers $headers -Body (@{ ref = "main" } | ConvertTo-Json) -ContentType "application/json" -UseBasicParsing
```

### 起動を確認する

```powershell
Invoke-RestMethod -Uri "https://api.github.com/repos/mrkm3845-web/Stock_app/actions/workflows/<ワークフロー>.yml/runs?per_page=3" -Headers $headers |
  Select-Object -ExpandProperty workflow_runs |
  ForEach-Object { "$($_.created_at) | $($_.status) | $($_.conclusion) | $($_.html_url)" }
```

### push の注意
- 日本語のコミットメッセージで `git commit` → `git push origin main`
- `rejected` のときは `git pull --rebase origin main` してから再 push
- **個人データ（例：`tradehistory(JP)_*.csv`）は絶対にコミットしない**
- トークンに `workflow` スコープ（fine-grained は Actions: write）が必要。403 のときは GitHub の Actions 画面から「Run workflow」で実行

### ワークフロー一覧

| ファイル | 役割 |
| :--- | :--- |
| `daily_main8.yml` | 技術スクリーニング（平日5回） |
| `daily_main8_ai.yml` | AI推奨（平日20:17 JST）。`recommendations.json` を生成（完了後に夜ブリーフィング送信） |
| `daily_briefing.yml` | 自律調査＆Discordブリーフィング（`morning`/`midday`/`preclose`/`evening`、GAS定刻起動対応） |
| `run_walkforward.yml` | 月次バックテスト＋パラメータ反映 |
| `weekly_review.yml` | 週次答え合わせ（土曜09:00 JST） |
| `plan_check_intraday.yml` | 作戦トリガー監視（日中・手動実行。自動監視は引け後EODに集約） |
| `notify_plan_update.yml` | 作戦台帳が更新されたらDiscordへ「作戦更新」通知（更新のたび） |
| `refresh_data_ai.yml` | 手動データ更新（スクリーナー＋AI。スマホからも実行可） |

---

## 3. 作戦ノートと作戦台帳の運用

週末に限らず、起動したタイミングの分析と作戦は `docs/weekend/` に残します（表示ページ: [`docs/weekend.html`](weekend.html)、実行ダッシュボード: [`docs/strategy.html`](strategy.html)）。

### 一発で作る（スキル経由）
- スキル: [`.agents/skills/strategy-note/SKILL.md`](../.agents/skills/strategy-note/SKILL.md) または opencode の `/strategy-note`（追加希望は後ろに記載）
- 他ハーネスでは [`prompts/strategy_note.md`](../prompts/strategy_note.md) と `python tools/prepare_strategy_note.py`（Windows代替: `tools/prepare_strategy_note.ps1`）を使用

### 作成前の鮮度判定・データ更新

```bash
python tools/plan_staleness.py
```

- `0`（更新不要）: その日の**確定終値**で最新・売買の変化なし → **何も上書きせず終了**
- `2`（価格が古い）/ `3`（売買が新しい）: 下のデータ更新へ進む
- `4`（当日の途中データ）: **作戦を作らず停止**。「引け後（15:30以降）に作り直す」
- 期待日は「**15:30より前なら前営業日**」。日中に作っても当日の途中値は使わない

```bash
uv run --no-project --python 3.11 --with pandas_market_calendars python tools/refresh_data_if_stale.py --refresh
```

- 更新後にもう一度 `plan_staleness.py` を実行し、**古いまま／途中データなら停止**（古い価格で台帳を作らない）
- AIキーがなければテクニカルのみ更新し、AIが古いままならその旨をノートに明記
- AIも今すぐ更新したいときは `refresh_data_ai.yml` を実行

### 作戦台帳（実行の正）
- `docs/strategy/active.json` … 保有・押し目/ブレイク・見送り・条件・ルール
- `docs/strategy/status.json` … 現在の状態（待機/接近/到達/損切/利確/失効）
- `docs/strategy/events.json` … トリガー履歴
- `docs/strategy/plans/{plan_id}.json` … 古い台帳の退避
- 価格トリガーと条件トリガーを分ける（例：指定価格に来ても銀行セクターが弱ければ買わない）
- **AIやスコアより台帳を優先**する。AIは提案、実行は台帳

### 約定・決済報告を受けたときの即反映手順
1. 公開情報ルール（株数・口座区分・損益額は書かない）を守り、`docs/strategy/active.json` の `positions` / `watchlist` / `market` / `data_date` / `updated_at` を更新する（買付なら `entry_price`・`entry_date`・`stop`・`take_profit`・`max_hold_until`・`status: "hold"` を登録）
2. その時点の地合い・ATRを踏まえた推奨OCO水準を提案する
3. `python tools/check_strategy_plan.py --mode eod --force` を実行して `status.json` / `events.json` を更新し、コミット＆`git push origin main` まで完了して以降の朝昼引け前夜ブリーフィングへ即反映させる（次回のCSV取得＋`/strategy-note` 実行時に正式突合する）

### 作戦ノートの形式ルール
- 新しいノート：`docs/weekend/{YYYY-MM-DD-HHmm}.json`（日本時間）
- 一覧：`docs/weekend/index.json` の先頭に追加
- 形式：`id` / `created_at` / `data_date` / `trade_history_last_date` / `trigger` / `title` / `lead` / `sections[{id, title, icon, html}]`
- 必須項目：「結論・保有とリスク・地合い・数字・前回からの変化・作戦・候補・守るルール・システム側の宿題」
- **公開ページのため、保有数量・損益額・口座情報・個人情報は一切書かない**（保有は銘柄コードとOCO水準まで）
- 取引履歴と市場データの日付がズレているときは、その旨をノートに明記する

### 作戦トリガー監視の前提
- 引け後に `daily_main8.yml`（17時台）と `daily_main8_ai.yml`（20時台）が `python tools/check_strategy_plan.py --mode eod` で確定チェック
- 日中に現在値で確認したいときは `plan_check_intraday.yml`（手動）または `python tools/check_strategy_plan.py --mode intraday` を実行
- 状態が変わったときだけDiscord通知（重複通知しない）
- **地合い・セクターの広がりは全銘柄で計算する**（`excluded`＝週足下向きを除かない）。**10銘柄未満は参考外**で `sector_ok` は条件NG
- **これは執行の見張り番であり、作戦ノートの生成・更新には使わない**
- GitHub Actions は遅延・未発火が起きるため「リアルタイムの損切り監視」として期待しない。**損切りは証券会社のOCOを必ず置く**

---

## 4. CHANGELOG 追記ルール

挙動・仕様・パラメータを変えたら、コミット前に [`CHANGELOG.md`](../CHANGELOG.md) の先頭へ追記する（新しい順・日本時間・1変更＝1ブロック）。

- 記載項目：**commit / 種別 / 変更 / 根拠・検証 / 影響・ロールバック / 関連**
- 検証コマンドや OOS の数字、更新した資料も残す
- bot の自動データ更新（`[skip ci]`）や誤字修正は不要
