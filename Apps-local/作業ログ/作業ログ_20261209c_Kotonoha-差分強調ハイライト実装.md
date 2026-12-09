# 作業ログ 2026-12-09（その3）— 差分強調（不一致・未承認の該当箇所を EN/JA でハイライト）実装

## 目的
「⚠要確認」（§11.20）と「未承認」（§11.19）のバッジは“どの行か”は示すが“どこが”問題かは本文で分からない。該当部分を**原文(EN)・訳文(JA)の本文でハイライト**し、レビューで目で追えるようにする。プラン＝`.claude\plans\smooth-dreaming-pnueli.md`（2026-12-09 承認済み）の実装。

## 実装（テンプレ `TM-Match-Explorer-demo.html` のみ・projects.py/エンジン不変）
- **トグル `#qahl`「差分強調」**（操作行・既定ON・`localStorage: kotonoha-qahl`）。`state.qahl`。render 末尾で `#rows.classList.toggle("qahl-on")`＋`highlightQA()`。
- **A. 数値・タグ不一致（赤・自動）**：`qaFlag(i)` 行で食い違いトークンのみ強調。
  - 数値：`_bag(_nums(src))` vs `_bag(_nums(tgt))` で**個数が合わない数値だけ**を off セット化 → EN/JA の**テキストノード**を走査し全半角両対応の数値正規表現でマッチ、正規化して off に含まれる語を `<mark class="hl-mismatch">`。共通一致の数字（例 2026）は非強調。
  - タグ：原文にあって訳に欠落の `{n}`（＋訳の余分な `{n}`）の**チップに `hl-mismatch-chip` クラス**（赤枠）。
- **B. 未承認(Fuzzy・自動)**：`s.status==="notapproved"&&!confirmed` 行に `naflag` クラス。
  - EN：CSS `#rows.qahl-on tr.naflag td.en ins/del` に**破線枠**（diff の ins/del を強調）。
  - JA（ベストエフォート）：一致元 TM 訳 `s.tm` と現訳の**共通前後をトリムした中央差分**を `<mark class="hl-fuzzy">`（黄）。チップ有り行・編集モードはスキップ。確定で消える。
- **安全**：ハイライトは**描画後 DOM のテキストノードのみ**に `<mark>` 挿入。`.tag`（チップ）・`MARK`（既存/検索mark）・`.jaedit`（編集欄）の内側は走査対象外＝HTML 非破壊。挿入は元ノード文字列のみ＝**描画 XSS を増やさない**（方針 [[security-review-policy]]）。色は検索 mark（黄/橙）と競合しない配色（不一致=赤系/Fuzzy=黄系）・ライト/ダーク両対応。
- 追加関数：`_normNum`/`_markTokens`/`_markNums`/`_markChip`/`_lcp`/`_lcsuf`/`_markJaFuzzy`/`highlightQA`（`qaCount` 直後）。

## 検証
- `node --check`：テンプレ＝OK。純ロジック単体（Node）＝T1「September 2026」↔「2026年1月」で off=["1"]（共通 2026 除外・狙い通り）、T3=["3"]、全角 T4=[]、タグ欠落 T5 en=[1,2]、JA中央差分 T6="2"・T8="クライアントIDとシークレット"・同一 T7=null。
- 既存記事2件パッチ後も `node --check` OK（2 script blocks）。

## 既存記事への適用（再解析なし・翻訳データ不変）
メモリ方針「UI変更はテンプレ＋既存HTML両方に適用」に従い、**有効な生成記事HTML 2件**（`ED2710-…-JA\_kotonoha\Creating DataFlows in Magic ETL.html`／`…\September 2026 Release Update Overview.html`）へ同一変更をスプライス適用。
- 手法：正本を真実源に、8編集を (start,end) アンカーで囲んだ区間を `python -I patch_qahl.py` で差し替え（SEG/META/edits は不変）。`_archive-*`・`Kotonoha-out` スナップショットは対象外。

## 同期・反映
- テンプレ `TM-Match-Explorer-demo.html` を 3ミラー（本番7.0・本番beta6・Apps-local beta6）へコピー＝ハッシュ一致確認（`E7C9D1A71814`）。旧 `Kotonoha\`（別バージョン）は対象外。
- マニュアル `Kotonoha-マニュアル_Rev7.0.md`：**§11.31 新設**＋§11.27 に参照一言＋§2.1 に 2026-12-09 行。pandoc で docx 再生成。md/docx を 3ミラーへ同期（md ハッシュ `1B4D86F3CCF1` 一致）。
- **ハブ再起動不要**（テンプレ/HTML のみ・serve 未変更）。既存記事は再解析なしで反映済み。

## 残・次
- 未push（本日分：差分強調・docx書式/游ゴシック・TM共有選択 等）。
- バックログ：検索ヒット用語ハイライト（今は対応不要）、複数ウィンドウ「取り込む」オプション、実行時 API 自動翻訳（APIキー要）。
