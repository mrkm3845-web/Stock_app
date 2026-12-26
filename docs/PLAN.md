# 開発計画（現在地と次の1手）

- **現在の基準コミット**: `9c73930`（2026-12-15・最小自動テスト追加コミット直前）
- **現在の実験・仕様基準**: `score_version = v3-research_upside-2026-10-18` / `experiment_id = research_upside_v3_2026-10` / `PROMPT_VERSION = 2026-11-22-1`
- **現在のテスト基準**: **中核自動テスト 11件 PASS**（`uv run --no-project --python 3.11 --with numpy --with pandas python -m unittest discover -s tests -v`、オフライン時は `--offline` 可）
- **過去の完了ログ**: [`docs/PLAN_ARCHIVE.md`](PLAN_ARCHIVE.md) へ退避済み（通常セッションでは参照不要）
- **現行仕様の正**: [`PROJECT_STATUS.md`](../PROJECT_STATUS.md)（詳細確認が必要なときだけ参照）

---

## 現在の運用フェーズ（固定観測中：〜2026-12-19）

- スコア重み（v3）およびセクター色閾値（緑50%／黄30%）は **`2026-12-19` まで固定観測**。
- 1週間の結果でスコア式や閾値を変更しない。

---

## 今回やるフェーズ（次の1手：2026-12-19 以降に着手）

**フェーズ名**: セクター色（`sector_color`）の閾値・赤業種除外の効果検証

### 完了条件（これが動けばOK）
- [ ] `docs/sector_colors.json` と `docs/picks/`・週次答え合わせ実績から、赤業種除外による取引回数減少・反転初動の取りこぼし・勝率／期待値への影響を集計・整理できている
- [ ] 閾値（緑50%／黄30%）を維持するか調整するかの結論と根拠がまとまっている（変更する場合は `docs/strategy_params.json` の `sector_color` を更新し、自動テスト6件が PASS している）
- [ ] 既存の `docs/history/`・`docs/picks/`・`docs/recommendations.json` のスキーマ互換性が保たれている

### 触る範囲・触らない範囲
- **変更予定**: 検証結果に応じた `docs/strategy_params.json`（`sector_color` セクションのみ）、`PROJECT_STATUS.md`、`docs/PLAN.md`、`CHANGELOG.md`
- **触らない**: v3スコア重み（`score_weights`）・`common/features.py` のスコア式・画面レイアウト
