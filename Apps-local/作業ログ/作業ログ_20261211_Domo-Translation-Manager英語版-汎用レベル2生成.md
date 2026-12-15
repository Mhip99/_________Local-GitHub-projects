# 作業ログ 2026-12-11 — Domo Translation Manager 英語版（汎用・レベル2）を EN/ に生成

DTM（Kotonoha 由来の配布版）の**英語版**を `Apps-local\Domo Translation Manager\EN\`＋`Documents\EN\` に新規生成。既存 `JA\`・`Documents\JA\`・Kotonoha-7.0 正本は不変。ユーザー確定方針：**全部英語化／汎用版（英→任意言語＝レベル2）／ファイル名も英語化／JA専用補助は残し英語で"for Japanese target"明記／外部ツール2本は同梱して単体動作**。

## 方針決定（対話で確定）
- 「汎用」には2レベルあることを提示→**レベル2（ターゲット言語の真のパラメータ化）**を選択。
- 月名不一致チェック・JA Version Check は**残す**（JA固有と明記）。
- ツールメニューの外部連携2件（JA Version Check / File comparison）は `..\File comparison\` 依存で社外では動かない→**EN\tools\ に同梱**して常に単体動作。

## 実装（Phase 0–6）
**Phase 0 雛形**：`JA\`→`EN\` コピー（`__pycache__` 等除外）、`起動_…`→`Start-…` 改名、`_projects.json` 空。

**Phase 1 ターゲット言語パラメータ化（レベル2）**
- `tm_index.py`：言語ゲート `startswith("ja")` を `src_pref/tgt_pref` 引数化。指紋に言語ペア追加。CLI `--src/tgt-lang`。
- `tm_io.py`/`tm_concordance.py`/`tm_writeback_lib.py`/`tm_writeback.py`：言語を全関数へ伝播。
- `doc_io.py`：出力docxの East-Asian フォントを**ターゲット言語で条件化**（ja→游ゴシック／zh→Microsoft YaHei／ko→Malgun Gothic／非CJK→強制せず）。`apply(..., tgt_lang=)`。
- `doc_export.py`/`tm_match_analysis.py`/`ui_glossary.py`：`--src/tgt-lang` 追加・索引へ伝播。エンジンは META に `srcLang/tgtLang` を注入。
- `TM-Match-Explorer-demo.html`：XLIFF の target-language を **`META.tgtLang` 駆動**、ターゲットセルのフォントに `system-ui` 追加（非日本語はOSフォント描画）。
- `doc_export.py` 未訳マーカー `〔未訳〕`→`[untranslated]`。
- `projects.py`：`run_project` のエンジン起動に `--src/tgt-lang`（プロジェクトの `tgt_lang`・既定 ja-JP）。作成ダイアログに **Target language 入力**追加→レコードに `tgt_lang/src_lang` 保存→エンジンへ。`lang="ja"`→`"en"`、文法チェック命令文を汎用英語（`en|ja` フィールド識別子は保持）。

**Phase 2 データ兼表示トークンの協調リネーム**：ステータス 作成済→Created／未解析→Unanalyzed／作業中→In progress／レビュー中→In review／完了→Done、ロール メインTM→Main TM／サブTM→Sub TM。辞書の全体一致で全箇所同時置換（台帳は空で移行不要）。`approved/notapproved`・CATJA キー・localStorage/JSONキーは保持。

**Phase 3 英語化（辞書方式）**：日本語断片を抽出（projects.py 897／テンプレ 682）→subagent 2体で JA→EN 辞書作成→**最長一致で安全適用**（英訳側クオートは曲線引用符に正規化して文字列リテラル破壊を防止）。各.pyモジュール・.bat・fonts CSS は直接英語化。`_projects.html` は `projects.py dashboard` で英語再生成。**月名チェックの `\s*月` 正規表現と `_JAMNAME` は辞書で誤置換→日本語データ/ロジックへ復元**（JA固有・意図的保持）。

**Phase 4 外部ツール同梱**：`ja_version_check.py`/`tm_ja_en.py`/`file_compare_fullset.py`/`translatable_util.py` を `EN\tools\` へコピー→subagent が英語化＋パス無害化（CLIインターフェース `--en/--ja/--published/--results/--no-tm`・位置target/`--current/--results/--label/--translatable-only` は保持）。`projects.py` の `VERSIONCHECK_SCRIPT`/`FILECOMPARE_SCRIPT` を `EN\tools\` へ向け直し。

**Phase 5 ドキュメント**：`EN\README.md` と `Documents\EN\Domo-Translation-Manager-Manual.md` を英訳（subagent）。章構成1〜11・§参照維持、ファイル名 Start-*・EN レイアウトへ更新。`Documents\EN` に pandoc資材＋英語 `_build-manual-docx.bat` を配置し docx 生成（pandoc exit 0・59KB）。

**Phase 6 E2E**：`projects.py serve` で HTTP 200・ダッシュボード**日本語0**・`lang=en`・タイトル英語。Target language 入力が表示。

## 検証
- 全.py `py_compile` OK。テンプレ・ダッシュボードの `<script>` `node --check` OK。
- 残存日本語：EN アプリ/ツールは `TM-Match-Explorer-demo.html` の**13字のみ**（月名チェックの `月`・`_JAMNAME`＝意図的JA固有）。他は0。マニュアルは意図的な例示日本語（JSONサンプル・月名・QA例）のみ。
- 個人情報/旧ブランド grep（Mhip99／Masaaki／C:\\Users／TM manaegment／Kotonoha／起動_／GitHub-production／Manager-7.0）＝**全0**。
- `.bak_predict` バックアップ削除済み。

## 留意・残
- コードベースが JA（ja決め打ち）と EN（パラメータ化）に**分岐**＝保守は2系統。必要時 JA へバックポート。
- 日本語以外のターゲットは実TMデータが無く完全テスト不可＝日本語ペアで回帰、他はコードレビューで担保（既定 ja-JP で現行挙動不変）。
- TMタブ/Concordance/writeback の projects.py 呼び出しは既定 ja-JP（主用途は英→日のため実害なし。多言語運用時に要配線）。
- `X-KT-Token` はコードの実ヘッダ名（略号）としてコード/マニュアル共に保持。
- 同梱ツールの依存（pandas/openpyxl 等）が無い環境では当該ボタンが失敗し得る。
