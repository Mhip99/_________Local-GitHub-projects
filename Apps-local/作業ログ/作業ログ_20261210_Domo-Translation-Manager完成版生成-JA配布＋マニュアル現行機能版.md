# 作業ログ 2026-12-10 — Domo Translation Manager（DTM）完成版の生成：JA 配布一式＋マニュアル「現行機能版」

Kotonoha（Ver.7.0）を**社内・社外へ共有できる完成版「Domo Translation Manager」**として切り出し。日本語版の**実行に必要なファイルのみ**を新パスへコピーし、ブランド名を全面リネーム、個人・内部パスを無害化。マニュアルは変更履歴を撤去し「現行機能の紹介」に書き換えた。

## 配布先（新規）
- アプリ本体：`Apps-local\Domo Translation Manager\JA\`
- マニュアル：`Apps-local\Domo Translation Manager\Documents\JA\`（アプリと分離）
- ※Kotonoha-7.0（正本）は**変更せず現状維持**（ユーザー指示「Kotonoha版は変更不要」）。DTM は Kotonoha からの派生コピーで、以後は別物として扱う。

## ① アプリ本体 JA\（実行に必要な最小構成）
- ランタイム .py 12本：`projects.py`（ハブ/サーバー）・`json_io`・`doc_io`・`doc_export`・`inject_mt`・`tm_index`・`tm_io`・`tm_match_analysis`・`tm_writeback`・`tm_writeback_lib`・`tm_concordance`・`ui_glossary`。
- `TM-Match-Explorer-demo.html`（テンプレ・名称は保持）、`fonts\`（woff2 ＋ `dtm-fonts.css`）。
- 起動系：`起動_Domo-Translation-Manager.bat`・`起動_LanguageTool.bat`・`_install-LanguageTool.bat`・`_dtm-paths.bat.sample`。
- 空のプロジェクト台帳 `_projects.json`（`{"projects":[]}`）＋再生成した `_projects.html`、`README.md`。
- **除外**（実行に不要・内部専用）：`__pycache__`・`_wip`・`_history.json`・`_uistate.json`・実 `_kotonoha-paths.bat`・旧 `TM-Match-Explorer.bat`（内部絶対パス埋め込み）・ユーザーの実データ入り `_projects.json`。

## ② リネーム（Kotonoha → Domo Translation Manager）
- 表示/ブランド `Kotonoha`→`Domo Translation Manager`、スラッグ `kotonoha-`→`dtm-`、`kotonoha`→`dtm`、`KOTONOHA`→`DTM`。
- ファイル名：起動 bat・マニュアル・`_dtm-paths.bat`・`dtm-fonts.css`。TMX `creationtool` も DTM。
- ※ヘッダ名 `X-KT-Token` は**コードの実ヘッダ名（略号・ブランド名ではない）**のため非変更（マニュアル記述もコードと一致）。

## ③ パス無害化（社外共有のため）
- `tm_match_analysis.py`/`tm_writeback.py`/`ui_glossary.py`/`projects.py` の**ハードコード絶対パス**（`C:\Users\Masaaki.Hori\…\TM manaegment\TM\___Working`）を**スクリプト相対**（`os.path.dirname(os.path.abspath(__file__))`／`HERE`）へ。既定キャッシュ/Live を `_Index`/`_Live_TM` に。
- 起動 bat は `CACHE=%~dp0_Index`。`_dtm-paths.bat`（任意・Git 管理外）で上書き可。

## ④ マニュアル「現行機能版」への書き換え（本日の主作業）
ユーザー指示：**現行機能の紹介にする／変更履歴は DTM では不要**（理由＝他ユーザーにはこれが最初のバージョンだから）。スクリプト（`_kt_tmp\dtm_manual_rewrite.py`・`dtm_fix_ch12.py`・`dtm_devers.py`）で機械的に適用：
- **イントロ**：旧「beta1 からの経緯」説明を撤去し、**現行機能の概要＋主な機能リスト**に差し替え。
- **変更履歴の撤去**：イントロの Rev ブロック引用（配布メモ `> 配布:` は保持）、**第2章「変更履歴」を章ごと削除**。
- **章番号の再採番**：3→2 … 11→10、12→11（セキュリティ）。`§N` 参照・サブ章（4a/4b/4c・7a/7b/7c・10.x・11.x）・旧 `§4a/5b/5c`→`§4a/4b/4c` も整合。
- **版・beta・日付注記の除去**（実質 change history）：章タイトル「beta5 以降の追加機能（beta5〜7.0）」→「機能詳細」、各節の「（Ver.7.0 内・YYYY-MM-DD）」「（beta6.31）」を削除、§7「beta1 と同一」記述・§8 速度表の「beta1／beta2 以降」対比を**現行挙動のみ**に、`VERSION`（=7.0）マーカー除去。
- **フロントマター**：title/author から版表記（7.0 / Rev.7.0）除去。
- **内部参照の除去**（社外共有）：内部リポジトリ URL（`github.com/Mhip99/…`）→「共有フォルダーをコピー」に一般化、版パス `Domo Translation Manager-7.0`→実構成 `Domo Translation Manager\JA`、変換で壊れた例示パス `C:\Domo Translation ManagerCache`→`C:\DTM-Cache`。README.md も同様に修正（`§12`→`§11` 追従）。
- 残存チェック：`Kotonoha`/`kotonoha`/`beta`/`Ver.7.0`/`Manager-7.0`/`Mhip99`/`Masaaki`/`C:\Users`/`TM manaegment` = **0**（アプリ・マニュアル両フォルダー）。残る「7.0」は全て `127.0.0.1` の一部。

## ⑤ docx 再生成・ビルド資材
- Kotonoha のビルド資材をブランド確認のうえ Documents\JA へ配置：`pandoc-reference.docx`（スタイルのみ）・`_cover-pagebreak.openxml`（改ページのみ＝ブランド文字列なし）。DTM 版 `_build-manual-docx.bat`（CRLF・UTF-8 BOM なし・pandoc オプションは Kotonoha 踏襲）を新規作成。
- `pandoc … --from commonmark_x+attributes --reference-doc … --toc --toc-depth=3 --include-before-body _cover-pagebreak.openxml` で `Domo-Translation-Manager-マニュアル.docx` を再生成（exit 0）。変更履歴章削除で md 145,996→88,158B・docx 94,573→65,042B に縮小。§1.8 の docx 再生成案内とも整合。

## 検証
- アプリ .py＝`py_compile` OK／テンプレ `<script>`＝`node --check` OK（前セッションで実施、本日 .py/.html は未変更）。
- マニュアル見出し構成：1〜11章＋4a-c/7a-c/10.1-10.31/11.1-11.3、孤立 `§` 参照なし。
- pandoc exit 0、docx は編集後 md と一致。

## 残・申し送り
- EN 版の生成は未実施（今回は JA のみ）。必要時は同手順でブランド/パス無害化を適用。
- セキュリティ章の「実装済み対策（2026-11-19）」の日付は**実装時点の事実**として残置（版進行マーカーではない）。
