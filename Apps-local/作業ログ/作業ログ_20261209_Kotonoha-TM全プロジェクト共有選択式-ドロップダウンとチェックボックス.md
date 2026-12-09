# 作業ログ 2026-12-09 — TM を全プロジェクト共有の選択式に（ドロップダウン／チェックボックス＋パス表示）

承認プラン `.claude\plans\smooth-dreaming-pnueli.md` を実装（`projects.py` のみ）。

## 背景
作成/編集で TM を毎回ファイルピッカーで指定＝過去に使った TM を再選択できない。要望＝一度どこかで指定した TM を全プロジェクトで選べる／ドロップダウン(メイン/Product)・チェックボックス(サブ)＋パス表示。

## 実装（`projects.py`）
- **A. 軽量一覧**：`/api/tm-list?count=0` 分岐追加→ `tm_list_rows(projects, with_count=False)`（`tm_io.count` を省略＝414MB XTM でも即応答）。既存 TMタブ（件数付き）は不変。
- **B. 共有ヘルパー**（openCreate 直前に新規）：
  - `knownTMs()`＝`/api/tm-list?count=0` 取得。
  - `tmPickField(label,hint,optional,get,set,{known,create})`＝**ドロップダウン `<select>`**（既知TM・value=path・title/下段にフルパス）＋「ファイルで選択/クラウド/（create時）新規作成/クリア」。新規選択は KNOWN に push。`f.__ktRefresh` で後からの一覧反映。
  - `tmSubField(label,hint,arr,{known})`＝**チェックボックス一覧**（既知TM＋現値、各行 basename＋フルパス）＋「＋ファイル/クラウド追加」。
- **作成/編集ダイアログ**：メイン=tmPickField(create:作成時true/編集false)、Product=tmPickField(optional)、サブ=tmSubField に差し替え。開くとき `knownTMs()` を取得し KNOWN へ push→各フィールド `__ktRefresh()`。現値が既知に無くても option/チェックで表示（落とさない）。`exists:false` は「（見つかりません）」。
- 保存ペイロード（`main_tm`/`product_tm`/`sub_tms`）は不変＝`/api/create`・`/api/set-tms` 改修なし。

## 検証
- `py_compile` OK。`tm_list_rows(with_count=False)`＝3 TM（Main-TM/Product XTM/University XTM）を count=None で返す。
- ダッシュボード HTML 生成→`<script>` node --check rc=0。`tmPickField/tmSubField/knownTMs/__ktRefresh//api/tm-list?count=0` 含有を確認。

## 同期・反映
- `projects.py` を 本番7.0・beta6×2 同期（相互一致確認後・全ハッシュ一致）。マニュアル §2.1＋docx 同期。
- ※`projects.py`（serve/ダッシュボード）変更＝**ハブ再起動後に有効**。テンプレ/記事再生成は不要。

## 残
- 未 push（本機能＋12-08 の再解析分・オーバーレイ テンプレ）＝次回まとめて push。
- バックアップ：`_Kotonoha-backup\projects_pre-sharedTM_<ts>.py`。
- バックログ：検索ヒット用語ハイライト（今は対応不要）／複数窓「取り込む」／実行時 API 自動翻訳。
