# カタログHTTP試験導入と比較記録


候補版の合否判定と統合結果は [INTEGRATION.md](INTEGRATION.md) を参照。
基準は perf/recognition-and-overlays の 8a2267701fb2924d3019320817cb8c9dcaae146e。
core は pyproject.toml の f3c955e18bb338a8cae355233984065642b80e83 固定版（0.3.0）。実験版はHTTPの参考のみ。
Spout・WebSocketの計測値はGit移行前の同一内容の版で取得。移行後はHTTP関連の回帰試験を再実施。
クラウドの work HEAD は 4f5fd18。WSの実装が違うため、下記のように基準版へ差分を載せて実行した。
候補版も別コピーで同じ試験を行い、版と結果を分けて保存する。

## 再現

PRブランチのHEADから再構成する例（Git Bash / Linux）。空の一時ディレクトリで行う。
HTTPの5ファイルと比較用ディレクトリは独立してレビューできる。

```sh
set -e
dir=$(mktemp -d)
git archive 8a2267701fb2924d3019320817cb8c9dcaae146e | tar -x -C "$dir"
git diff 8a22677 HEAD -- src/html_server.py misc/test_html_server.py pyproject.toml uv.lock setup.py > "$dir/http.patch"
cp -R misc/core_pilot "$dir/misc/"
cd "$dir"
git apply http.patch
```

DEVELOPING.md に従い infnotebook と必要な認識資材を用意する。既存の個人設定、ログ、プレー記録を持ち込まない。
Linuxでは下記を実行。比較は既知の未対応を表示する手動試験で、終了コードだけでは採否を判定しない。

```sh
export UV_PROJECT_ENVIRONMENT="$PWD/.codex-venv"
uv lock --check && uv sync --locked
py=.codex-venv/bin/python
QT_QPA_PLATFORM=offscreen "$py" -B -m unittest misc.test_html_server misc.test_app_shutdown misc.test_spout_capture misc.test_random_lane_websocket misc.test_html_catalog misc.test_recognition_loop
"$py" -B -m misc.core_pilot.spout
"$py" -B -m misc.core_pilot.load
"$py" -B -m misc.core_pilot.compat
```

## HTTPと配布

Linux x86_64、Python 3.12.14、uv 0.13.9。固定URLから取得、lock --check、新規環境への sync --locked、上記43件成功。
127.0.0.1、再利用禁止、template下と out/websocket.css の200と no-cache、config.json と out/other.css の404、
占有時の失敗とログ、二重停止、再起動を一時ポートで確認。既定8768と変更9876の保存は既存テストで確認。
実際の8768でのOBS接続は未確認。

src/html_server.py は純減15行。バインド、ポート再利用・スレッド設定、キャッシュとアクセスログの制御を移管。
公開判定、起動停止、エラー表示用の戻り値、ログ、URL生成はアプリに維持。
既存の直接依存を保持し、extrasなしの1件追加。lockのextrasは配布メタデータ。新たな推移依存なし。
初回取得にはGitHubへのアクセスまたはキャッシュが必要。cx_Freeze includes に loopback_http を追加。
Linuxの build は winsound がなく停止。Windows配布サイズ差、起動、終了は未測定。採用は配布確認待ち。
切り戻しは上の一時コピーで git apply --check -R http.patch 後に git apply -R http.patch を実行し、再同期・再ビルド。
比較スクリプトはcore依存が必要なため切り戻し後の環境では実行しない。

## Spout

NumPy 2.4.1、OpenCV 4.14.0（2スレッド）。同一1920×1080 RGBA、GL関数は空実装。
各10回予熱、毎回先後を交換して各100回。画素一致、入力を書き換えた次フレーム後の旧画像不変を両方で確認。

|試行|アプリ p50 / p95 ms|core p50 / p95 ms|
|---|---:|---:|
|1|0.237 / 0.391|9.560 / 12.410|
|2|0.195 / 0.290|9.427 / 10.763|
|3|0.200 / 0.331|9.153 / 9.593|
|中央値|0.200 / 0.331|9.427 / 10.763|

p95差 +10.432 ms。暫定許容幅0.5 msを超過。GPU転送、実受信FPS、解析時間は含まない。
coreのスライスコピーを高速化し、旧フレームの所有権と読み取り専用契約を保つ必要がある。
SDVXと復旧・停止試験を共有できる見込みがある一方、解像度補正とRANDOM解析はアプリ側に残す。

## WebSocket

websockets 16.0。履歴0の送信開始を確認し1〜99を発行。遅い側を1.8秒の期限内に解放。
待機は処理中を除く。直列は試験側FIFOから1件ずつ broadcast_json を待つ方式。
並列は別の負荷試験で、待機列を設けず100タスクを起動。coreにアプリのキュー機能はない。

|方式|最大同時送信 速/遅|最大待機 遅|解放前の速い側|終了値 速/遅|停止後の残タスク|
|---|---:|---:|---:|---:|---:|
|現行|1/1|1|99|99/99|0|
|core直列|1/1|99|0|99/99|0|
|core並列負荷|1/100|専用列なし|99|99/99|0|

解放後に完送して停止。停止中の通信断や送信ブロック継続時のキャンセルは別途検証が必要。
ローカル実通信は一時ポートで受信の空白150 msを区切りにした。core側は試験専用Adapterが7状態、JSON、再要求を実装。

|契約|現行|core＋Adapter|
|---|---|---|
|無指定7種、rival_images、空辞書クリア、再要求、接続0から復帰|成功|成功|
|registered → waiting|成功|逐次送信で成功|
|topics=graph|graphのみ|全7種|
|無効購読で1008|成功|切断なし|
|初回0の送信直後、登録完了前に1を発行|0→1|0のみ、再要求で1|

初期同期の順番を固定した再現試験。実環境での発生率は不明。
coreは on_connect 完了後にpeerを登録するため、途中の更新を補う仕組みが必要。
接続ごとの単一送信、通常状態の最新1件への集約、遷移順維持、停止時の回収、パス参照と切断APIを検討する。
購読判定・JSONはアプリに置く。core既定のlocalhostとOrigin制限も既存LAN・OBS接続への影響を確認する。
両アプリで制御の重複が残る場合は導入範囲を再評価する。

## Windows実機での残試験

一時コピーでWindows x64 CPython 3.12を使う。PowerShellで各コマンドの失敗時は中断する。

```powershell
$env:UV_PROJECT_ENVIRONMENT = Join-Path $PWD ".codex-venv"
uv lock --check
if ($LASTEXITCODE) { throw "lock failed" }
uv sync --locked --python 3.12
if ($LASTEXITCODE) { throw "sync failed" }
$py = ".\.codex-venv\Scripts\python.exe"
& $py -B -m unittest -v misc.test_html_server misc.test_app_shutdown misc.test_html_catalog misc.test_spout_capture misc.test_random_lane_websocket misc.test_recognition_loop
if ($LASTEXITCODE) { throw "tests failed" }
foreach ($m in "spout","load","compat") {
    & $py -B -m "misc.core_pilot.$m"
    if ($LASTEXITCODE) { throw $m }
}
& $py setup.py build
if ($LASTEXITCODE) { throw "build failed" }
Get-ChildItem build/exe.* -Recurse -File | Measure-Object Length -Sum
$env:INFDC_PERF = "1"
& $py notes_counter.pyw
```

1. 同じ資材・Pythonで未変更8a22677も別の空コピーでビルドし、exeディレクトリの合計バイト差を記録。
   build/exe.* 一式をソース外にコピーし、その場所から notes_counter.exe を起動。配布先へ同期しない。
2. OBSブラウザソースにカタログURLを貼り、8768と設定変更後の9876で表示・CSS・更新を確認。
   終了、再起動後の再接続とポート解放、記録の保存、終了時の残プロセスを確認。
   別端末で python -m http.server 9876 --bind 127.0.0.1 を先に起動した場合は競合通知と代替ポートなしを確認。
3. OBSの同一Spout送信元、1080p/60fpsで解析OFFとONを各60秒×3回。log/performance.log の10秒ごとの
   spout.receive、spout.readback、spout.rgb、spout.callback、lane.* の件数とp50/p95を分けて記録。
   解析ONで連番付き映像と受信・解析件数を照合し、意図的な間引きがないことを確認。
   720p→1080p、送信停止5秒→再開、復旧待ち中の終了を試し、画像・復帰時間・停止待ち時間を記録。
4. 今回の製品は現行受信・配信のみ。将来の候補は独立した検証コピーで同条件を再測定。
   同一時間窓のp95の3試行中央値の悪化が max(0.5 ms, 基準の10%) 以内、互換性と記録・表示・終了の回帰なしを確認する。
