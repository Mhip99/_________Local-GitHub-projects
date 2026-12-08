# 作業ログ 2026-12-07 — MT再反映の明示化（既定ON・ログ表示）＋ September docx の MT翻訳

## 1. September docx の MT 翻訳（11文）→反映
再解析後の記事（12セグメント・文単位）のうち MT 対象 11 文（TM に無い9月新機能）をセッション翻訳→ `mt-done.jsonl`→ `inject_mt.py` で反映。filled 11・空0。`{1}新機能{2}`/`{3}リリースノート - 2026年9月{4}`/`{5}Domo Drop 動画{6}` のリンクチップ＋訳を保持。mt-done 規定パス保存（再解析で自動再反映）。セッション翻訳＝追加課金なし。

## 2. MT再反映の明示化（ユーザー依頼「実行時に mt-done があれば自動反映を UI既定ON・ログ表示」）
挙動自体は従来から run_project が無条件で実施。これを**明示化・可視化・制御可能**にした（`doc_io` 等は無関係・`projects.py` のみ）。
- **run_project**：再反映を `p.get("auto_inject_mt", True)` でゲート。各記事の反映セグメント数を `inject_mt_run` のログ `filled:` から集計し、`log("  MT再反映: <file>（N セグメント）")`＋末尾に要約 `「MT再反映（既定ON・mt-done から）: X 記事／計 Y セグメント（ローカル処理・課金なし）」`。結果 dict に `mt_reinjected={articles,segments,enabled}`。
- **create_project_full**：引数 `auto_inject_mt=True` 追加＋保存。`/api/create` が payload から受領。
- **作成ダイアログ**：チェックボックス「MT再反映（既定ON）：実行時に保存済み MT 訳があれば自動で記事へ再反映」。localStorage `kotonoha-proj-autoinjectmt` 既定ON。ヒントに「ローカル処理・AI呼び出し/従量課金なし・新規翻訳生成は含まない」。
- **編集ダイアログ**：同トグル追加。保存は新規 `/api/set-autoinject`（update→save・履歴記録）。`build_rows` に `auto_inject_mt` 追加（ダイアログが現値を表示）。
- **トースト**：実行完了/作成+実行の両経路で「…／MT再反映 X 記事・Y セグメント」を表示。

## 課金の整理（ユーザー確認事項）
- **MT反映（inject）＝ローカルのみ＝従量課金なし**（むしろ既定で自動実施）。
- 課金が生じるのは「APIキーで実行時に自動 Claude 翻訳」を入れた場合のみ（バックログ・未実装）。翻訳生成は当面セッション（Claude Code 枠）。

## 検証・同期
- `py_compile` OK。build_rows 既存3件とも `auto_inject_mt=True`。create 既定True・指定False 動作確認。
- `projects.py` を 本番7.0・beta6×2 へ同期（3ミラー相互一致を確認後・全ハッシュ一致）。マニュアル §2.1 追記＋docx 再生成・同期。
- ※`projects.py`（serve/ダッシュボード）変更のため **ハブ再起動後に有効**。既存プロジェクトは `get(...,True)` で既に実質ON。

## 3. September docx #0 の誤訳修正＋QA「月名の不一致」検出を追加
- 事象：#0「September 2026 Release Update」の訳が**「2026年1月リリース最新情報」**＝**月が「1月」**。原因＝75% Fuzzy 下訳が、過去の「January 2026 Release Update」TM 訳（University XTM・notapproved）を**そのまま使い回し**、月名を自動置換しないため。数値QAは「2026」一致・「September↔1月」は月名のためすり抜け。
- 修正A：`_wip\September 2026 Release Update Overview.json` の `edits["0"]="2026年9月リリース最新情報"`（未確定・Ctrl+F5 で TEP 表示）。
- QA強化：テンプレ `TM-Match-Explorer-demo.html` に **`#qa_month`（既定ON）＋`runMonthCheck()`** を追加。原文の英語月名（full name）↔訳文 `(\d{1,2})月` を集合比較し不一致を一覧（原文に月名がある行のみ対象）。node --check OK・ロジック単体テスト（Sep↔1月=不一致／Sep↔9月=一致／月名なし=対象外／訳に月なし=検出）。テンプレのみ＝**記事は再生成/再解析で反映**（ハブ再起動不要）。マニュアル §11.27＋§2.1、docx 再生成、テンプレ＋マニュアル 3ミラー同期。

## 残
- 先週分＋本日分の GitHub push（指示待ち）。
- **September docx を再解析**すると月名チェックが記事に入る（#0 の 9月修正は _wip で保持）。他記事（ED2710／Manage Workflows）も再解析で月名チェック反映。
- バックログ：複数ウィンドウ「取り込む」／実行時 API 自動翻訳。
