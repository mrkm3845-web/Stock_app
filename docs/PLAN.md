# 開発計画（現在地と次の1手）

- **現在の基準コミット**: `025815f`（2026-12-09・本ドキュメント整理直前）
- **現在の実験・仕様基準**: `score_version = v3-research_upside-2026-10-18` / `experiment_id = research_upside_v3_2026-10` / `PROMPT_VERSION = 2026-11-22-1`
- **現在のテスト基準**: 自動テスト 0件（コード変更時は `py_compile` と対象関数のスモーク確認で検証中）
- **過去の完了ログ**: [`docs/PLAN_ARCHIVE.md`](PLAN_ARCHIVE.md) へ退避済み（通常セッションでは参照不要）
- **現行仕様の正**: [`PROJECT_STATUS.md`](../PROJECT_STATUS.md)（詳細確認が必要なときだけ参照）

---

## 現在の運用フェーズ（固定観測中：〜2026-12-19）

- スコア重み（v3）およびセクター色閾値（緑50%／黄30%）は **`2026-12-19` まで固定観測**。
- 1週間の結果でスコア式や閾値を変更しない。

---

## 今回やるフェーズ（次の1手・着手待ち）

**フェーズ名**: 壊れやすい中核ロジックの最小自動テスト整備（3〜5件）

### 完了条件（これが動けばOK）
- [ ] `common/features.py`（v3スコア計算・価格帯除外・エントリー判定）と `tools/check_strategy_plan.py`（到達／損切／利確判定）の基本ケースを検証する最小テストが追加されている
- [ ] ローカルで `uv run --no-project --python 3.11 --with pytest ...`（または `unittest`）により全件 PASS する
- [ ] 既存の `main8.py`・`docs/strategy_params.json`・出力JSONスキーマに一切の変更がない

### 触る範囲・触らない範囲
- **変更予定**: `tests/` 配下の新規テストファイル、`docs/PLAN.md`、`CHANGELOG.md`
- **触らない**: `main8.py`、`common/`、`tools/` の既存ロジック、`docs/strategy_params.json`、スコア重み・セクター色閾値

---

## 次の予約マイルストーン（着手は期限以降）
- **2026-12-19 以降**: `docs/sector_colors.json` と `docs/picks/` の実績から、セクター色（`sector_color`）の閾値と赤業種除外の効果を検証する（別フェーズとして切り出す）。
