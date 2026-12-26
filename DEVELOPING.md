# 開発者向け手順

利用者向けの説明は [GitHub Pages](https://dj-kata.github.io/inf_daken_counter_obsw/) にまとめています。
マニュアルの編集・プレビュー・公開については [ドキュメント作業者向け手順](docs/README.md) を参照してください。

## 環境構築・ビルド

Windows版uvのインストールが必要となります。(以下wuvとして記載)
```bash
git clone https://github.com/dj-kata/inf_daken_counter_obsw.git
cd inf_daken_counter_obsw
git clone https://github.com/kaktuswald/inf-notebook.git infnotebook
touch infnotebook/__init__.py

# (Windows版uvを使う)
wuv sync

# inf-notebook実行時に生成される最新のresourcesディレクトリをコピー
cp -a /path/to/inf-notebook/resources ./

make
```

ビルドと動作確認用ディレクトリへの同期は `make build-sync` でまとめて実行できます。
配布用ファイルの準備後、ZIP作成と `/mnt/d/bin/YouTubeLive` への `rsync -av` を並列実行します。
同期先は `make build-sync SYNC_DEST=/path/to/destination` で変更できます。
ZIPが不要な場合は `make sync` でビルド・準備・同期だけを実行できます。
従来の `make` はZIP作成のみです。

## inf-notebookのリソース更新

アプリの起動時と同じ認証情報を使い、Windows版Pythonで次を実行すると、GUIを起動せずに上流の `resources.resources_dirname` が指すディレクトリを更新できます。

```bash
python misc/update_infnotebook_resources.py
```

GUI・手動更新ともに、更新が必要なファイルだけを取得し、曲名変更JSONまたはgzipとpickleの形式を検査します。
pickleの命令は検査時に実行せず、プロトコルとスタックの整合性を確認します。
手動更新ではさらに、未定義の参照と展開後のファイル末尾を越えるフレームを拒否します。
この形式検査では、実際に読み込めることやデータの内容が正しいことまでは保証しません。
GUIはさらに上流のローダーで固有名の作業ファイルを読み込みます。読込失敗や読込中の強制終了では本体・時刻ともに旧版のままです。
初回は本体を作成しません。読込成功後に本体を置換してメモリに反映し、最後に更新時刻を置換します。
本体置換後に時刻の保存に失敗した場合は、新しい本体と古い時刻（初回は時刻なし）が残り、次回に再取得します。
終了時は通信を待たず、未完了の更新は次回の確認時に再取得します。
強制終了で残った `.part` や `.part.res` は読み込みません。既に破損して起動時のインポートに失敗するファイルや、
旧方式で本体と更新時刻が食い違ったファイルの自動復旧は対象外です。

各ファイルの「更新」「最新」「失敗」を表示し、失敗があれば終了コード1を返します。
`songinfo.infdc` を再生成するには、更新後に `python misc/update_db.py` を実行します。

## 難易度表データの更新

DB更新時、片手難易度表は通常ネットワーク取得せず `misc/katate_difficulty.csv` があればそれを使います。Google SheetsからCSVを手動ダウンロードして以下のどちらかで更新できます。

```bash
python misc/update_db.py --katate-csv misc/katate_difficulty.csv
python misc/update_katate_difficulty.py --input-csv misc/katate_difficulty.csv
```

従来通り片手難易度表をオンライン取得したい場合は `python misc/update_db.py --download-katate` を使います。
[SP☆9・☆10ノマゲ以下クリア難易度表](https://docs.google.com/spreadsheets/d/11ugU51yM8iu-8-62JO0exOwozz4HKIf8g4BIAuHEq0g/edit)も同様に、`misc/sp_level_difficulty_9.csv` と `misc/sp_level_difficulty_10.csv` がそろっていればDB更新時に取り込みます。オンライン取得する場合は次を使います。

```bash
python misc/update_db.py --download-sp-level-difficulty
python misc/update_sp_level_difficulty.py
```

SP☆9・☆10の情報だけを更新する場合は、他のDB生成依存を読み込まない `python -m misc.update_sp_level_difficulty` を推奨します。

[SP☆11 難易度表保管所(仮)](https://w.atwiki.jp/bemani2sp11/)のノマゲ・ハード難易度も、`misc/sp11_difficulty_clear.html`と`misc/sp11_difficulty_hard.html`がそろっていればDB更新時に取り込みます。オンライン取得する場合、または☆11だけを更新する場合は次を使います。

```bash
python misc/update_db.py --download-sp11-difficulty
python -m misc.update_sp11_difficulty
```

保存済みHTMLの場所を変える場合、`update_db.py`では`--sp11-clear-html`と`--sp11-hard-html`、専用コマンドでは`--clear-html`と`--hard-html`でそれぞれ指定できます。Wiki側のブラウザ確認でオンライン取得できない場合は、ブラウザでノマゲ表・ハード表を保存して使用してください。

DP非公式難易度表は `--download` 指定時にバージョン1から34までを取得します。上限は `--dp-unofficial-max-version` で変更できます。

## 認識・配信の計測

起動前に環境変数 `INFDC_PERF=1` を設定すると、約10秒ごとにログへ処理時間（ms）の中央値、p95、p99、最大値と件数を出力します。各項目の保持上限は直近4,096件です。通常は無効です。

- `timer.interval` と `main_loop` で100msタイマーの実際の間隔と処理時間を比較します。
- `spout.readback`、`spout.fallback`、`spout.rgb`、`spout.resize`、`spout.callback` を個別に確認します。`frame.reused` は前回と同じ画像を参照したときの画像の経過時間です。
- `lane.first_event` はプレー開始から最初のレーン検出までの時間です。`db.rows` は検索で復元した行数、`history.reused` は履歴の再利用回数です。
- `ws.json_bytes.*` は生成したJSONの圧縮前サイズです。`ws.send.*` は送信処理の時間です。OBSでの表示遅延は別途録画して確認してください。

RANDOM配置認識を無効にした状態でのみ、`INFDC_SPOUT_HZ=15` または `20` でGPU読み戻しの上限を試せます。送信元の監視と新規フレーム通知がない場合の定期取得は継続します。環境変数を解除して再起動すると従来の頻度に戻ります。実機比較では同じ映像を使い、打鍵数、リザルト、配置、先頭イベント、OBS描画遅延を確認してください。

## GitHub ActionsでのWindowsビルド・リリース

Actions の **Windows release** → **Run workflow** で指定します。

1. **手動公開・タグ公開共通の準備**として、公開予定のバージョンの
   `release-notes/3.11.0.md`（UTF-8 BOMなし、LF）を main に取り込みます。
   このノートを含むコミットを実機確認・正式公開の対象にします。
   `main`（または検証用ブランチ）を選び、モードを **ビルドのみ**、
   バージョンを例として `3.11.0` に設定して実行します。
   ビルド・回帰・ZIP検査・起動確認が成功した後、Artifacts の
   `inf-daken-counter-3.11.0-<commit>` をダウンロードしてください。
2. Actions が生成する外側の Artifact を展開し、中の
   `inf_daken_counter.zip` を隔離フォルダへ展開して実機確認します。
   配布物そのものは従来と同じ形式です（`inf_daken_counter/notes_counter.exe`、
   `version.txt`、`lib/` 等を格納する ZIP 1個）。外側の Artifact は
   GitHub のダウンロード用コンテナであり、Release には内側の ZIP だけが付きます。
3. 手動で正式公開する場合は、手順1のノートを含む main で
   **正式リリース**を選び同じバージョンを入力します。
   実機確認時のコミット SHA を `tested_commit` に入れると、異なるコミットの公開を拒否します。
   正式公開は再ビルドするため、実機確認後に main が更新された場合は再検証してください。
4. または手順1〜2で実機確認した、ノートを含む main のコミットに
   新規の数値タグ（例 `3.11.0`）を作成し push すると正式公開を実行します。
   バージョンはタグから取得し、ノートはタグの参照先コミットから読み込みます。
   タグ作成後に main へノートを追加しても既存タグの参照先は変わらず、
   同じタグの再実行では解消しません。

手動ビルドのバージョン、タグのバージョンは配布先の `version.txt` と
cx_Freeze のビルドメタデータへ反映します。Git 上の `version.txt` は変更しません。
PRとmainへの通常pushは、既存 `version.txt` を使うビルド検証のみです。
正式公開は新規タグに限定し、同じタグのReleaseやDraftがある場合は停止します。
書き込み権限は公開ジョブに限定し、DraftにZIPをアップロードしてID、サイズ、
SHA-256を確認してから公開します。公開後に正式URLを再確認します。
失敗時にタグやDraftを自動削除・上書きしないので、状態を確認してから再試行してください。

### CIの認識リソースと認証情報

CIは `misc/release_inputs.py` で固定した公開版 inf-notebook のコミットから、
必要なモジュールと認識リソースだけを取得します。従来の `kata.patch` の
リソースパス変更のみを適用します。新しい認識リソースが必要になった際は、
上流のコミットとファイル一覧を更新・実機検証してください。
選曲・リザルト・曲一覧の辞書は `misc/release_resources/` に保存した
検証済みの同一世代の認識データ6ファイル（3辞書と対応するtimestamp）を使用します。
`manifest.json` に由来と各ファイルのSHA-256を記録します。更新時は認可済み環境で
最新の `infnotebook/resources` から指定6ファイルだけをコピーし、由来とハッシュを
更新してください。認証情報・その他のファイルは登録しないでください。
CIは `songinfo.infdc` の全曲名を選曲・リザルト・曲一覧の辞書とそれぞれ完全一致で
照合し、未収録曲が1曲でもある場合はビルド・公開を停止して曲名を表示します。
固定上流コミットの `musicnamechanges.res` に明記された旧名だけは、全旧譜面について
新名のchart_id・プレースタイル・難易度・レベルがDB上で一致することを確認した上で、
検査用の曲名集合を新名に揃えます。DB・既存ID・認識辞書そのものは変更しません。
新名がいずれかの辞書にない場合、対応譜面が不足・不一致の場合、または変更表が
固定ハッシュと異なる場合は停止します。表にない表記差は従来どおり検出します。
配布直前にも実際のステージ内容とハッシュ・収録曲を再検証します。
この検査は辞書の収録範囲を保証するもので、実画面での認識は実機確認が必要です。
上流の `deeper1.0.res` は固定コミットに未収録で、打鍵カウンタの認識には使用しないため
CI配布には含めません（旧版の `deeper0.3.res` で代用しません）。

**GCSサービスアカウント秘密鍵は配布不可**です（XOR/Base64変換しても秘密にはなりません）。
CIには実認証情報を渡さず、認証情報モジュールや設定・DB・ログを含めません。
新規CI配布版は同梱リソースで動作し、GCSからの自動更新は認証情報がない場合は行いません。
従来のローカル開発用認証モジュールは引き続き利用できます。
GCS更新を使用する認可済み開発者は、配布物とは別の安全な場所にある
サービスアカウントJSONのパスを `GOOGLE_APPLICATION_CREDENTIALS` で指定できます。
鍵そのものをGitやArtifactに登録しないでください。
