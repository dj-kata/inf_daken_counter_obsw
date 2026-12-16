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

OBSカタログ用のローカルHTTPサーバーは `stream_helper_core` を利用します。
依存先は `pyproject.toml` と `uv.lock` でGitHubのコミット固定ソースアーカイブを指定しています。
coreはSHA-256形式のGitリポジトリなので、uvのGit依存ではなくアーカイブURLを使います。
Windowsの開発・ビルド環境にもその依存をインストールしてから起動してください。
ゲーム固有の配信ファイルの制限とポート管理は打鍵カウンタ側に残しています。

## inf-notebookのリソース更新

アプリの起動時と同じ認証情報を使い、Windows版Pythonで次を実行すると、GUIを起動せずに `infnotebook/resources` を更新できます。

```bash
python misc/update_infnotebook_resources.py
```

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
