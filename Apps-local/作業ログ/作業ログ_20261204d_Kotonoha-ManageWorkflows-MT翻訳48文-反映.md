# 作業ログ 2026-12-04（その4）— Manage Workflows の MT 翻訳（48文）→ 反映

## 背景
XTM 破損修復後、「Manage Workflows-CB」をハブで実行（17:13・282seg・MT 48文）。MT 対象 48 文をセッション翻訳（私）→ mt-done 作成 → 反映。

## 実施
- mt-todo（`…\ED2704-07-…\1_Source\_kotonoha\Manage Workflows.html.mt-todo.json`・48文）を抽出（i・英文・最有力TM候補・用語集）。
- 48 文を日本語訳（Product TM の文体・用語集・TM 候補に準拠、**`{n}` インライン保護を維持**）。用語統一＝ワークフロー／権限／許可／インスタンス／展開（deploy）／バージョン／リカバリ／三点メニュー（***）／モーダル／ランディングページ／実行リスト 等。
- `mt-done.jsonl` を規定パス `…\_kotonoha\Manage Workflows.html.mt-done.jsonl`（48行・`{"i":N,"ja":…}`）に保存。
- `inject_mt.py --html … --mt …`（single）で記事へ反映：**filled 48・out-of-range 0・MT rows still empty 0**。_projects.json は未変更（ハブ競合なし）。
- 検証：記事に訳文と `{n}`（例 `{1}許可{2}`・`{5}アクティブ{6}`）・UI ラベル `［実行を編集］` 等を確認。

## 効果・残
- 日本語列に 48 文の MT 下訳が入り、残り約234文は実行時の TM 下訳（≥75%）。TEP で要レビュー。
- mt-done が規定パスにあるため、今後「実行」で MT 自動再反映（消えない）。
- セッション翻訳＝追加 API 従量課金なし。
- 次：ユーザーが Manage Workflows の TEP（Ctrl+F5／「再開」）で確認・編集・確定 → TEP完了で TM 書き戻し。
