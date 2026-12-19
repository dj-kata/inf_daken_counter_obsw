# PR #71 統合確認

## 判定

- HTTPはLinuxの受入条件を満たした。Windows配布版の確認待ち。製品は固定版のまま。
- SpoutはOpenCV注入でCPU変換の暫定目安を満たした。既定NumPyは超過。実機受信・記録は未判定。
- WSは移植保留。アカウント切替直後に旧ライバル画像が再配信された。候補の送信制御だけでは解消しない。

## 対象と読込元

|記号|完全ID|検証用コピー|
|---|---|---|
|比較元|8a2267701fb2924d3019320817cb8c9dcaae146e|perf/recognition-and-overlays|
|B|31d6693863ebcb9442009f2508dae89d74a71e14|/workspace/scratch/B|
|A|d9fb6baf23e5315f66cd332f8b7e4885415e9815|/workspace/scratch/AB にAを展開してB差分を適用|
|固定|f3c955e18bb338a8cae355233984065642b80e83|各アプリ直下の .codex-venv/lib/python3.12/site-packages/stream_helper_core/|
|C|dc4c6c9b0762782442c343109a11d2db97ad4824|/workspace/scratch/C/src/stream_helper_core/|
|C2|78ce642c229aef5b7df5049cbc313a5282bc1bc6|/workspace/scratch/C2/src/stream_helper_core/|

Linux、CPython 3.12.14。アプリ側は各コピーの src/websocket_server.py。
固定版は direct_url.json と loopback_http.py のパス、両候補は別クローンのHEAD、srcの変更有無、
実際の spout.py、state_publisher.py、websocket.py を確認。3版の loopback_http.py は同一。
製品の pyproject.toml と uv.lock のURLは固定IDで一致。比較コードは手動実行専用。

## 固定版のHTTP回帰

|対象|uv lock --check / sync --locked|Python|Node|
|---|---|---|---|
|B|成功|43/43|34/35|
|A＋B|成功|46/46|35/35|

スキップなし。Bの失敗は test_lane_option.cjs が初期URLの /?topics=random_lane を期待しない既知差分。
Aのテストで解消。localhost限定、既定8768と変更の保存、許可ファイルの200・no-cache、非公開の404、
ポート競合、二重停止、再起動を確認した。固定版の load と compat は両構成で従来の既知差を再現。
従来の測定表とコマンドは [README](README.md) に保持した。

## 候補版のCPU変換

各欄は p50 / p95 の3試行中央値（ms）。OpenCV 4.14.0、2スレッド。
1080p、同じRGBAバッファ、GLは空実装。各10回予熱、各100回、先頭を交代。
直接変換はアプリと同じ式。候補は受信ループの初期化で変換器を設定し、テクスチャ読み出しを計測。
画素・旧画像不変は3経路、読み取り専用はcoreの2経路で全件成功。直接のOpenCV出力は書き込み可能。

|構成|直接|注入|既定NumPy|
|---|---:|---:|---:|
|B＋C|0.212 / 0.367|0.210 / 0.380|9.855 / 11.370|
|A＋B＋C|0.212 / 0.318|0.213 / 0.317|9.614 / 11.179|
|B＋C2|0.225 / 0.409|0.220 / 0.439|9.922 / 11.311|
|A＋B＋C2|0.252 / 0.359|0.246 / 0.408|9.363 / 11.816|

C2の同一模擬試験 test_spout_*.py を両候補に実施。Cは13テスト中、受信時間変動3件と失敗直後の
新規フラグ2サブケースで失敗。C2は13/13成功。GPUや実機の入力欠落までは判定できない。

## 候補版のWS

4構成とも ws 成功、switch 失敗。スキップなし。通常のCIには含めない。

- 実通信で7種、graph限定、無効1008、空辞書、再要求、接続0から復帰、初回0の送信後に登録前の1が届くことを確認。
  registered → waiting を保持し、recording / analyzing / partial の同一連続分のみ集約。
  graphを挟んだpartialは別々に届いた。発行側超過で最新値に復帰。個別キュー超過で1013切断後、再接続で最新値を取得。
- 模擬2接続では初回0を止めても速い側が99、解除後の遅い側は0→99。最大同時送信・待機各1、終了時残留0。
- 実際のループバックWSでOriginなしは全設定で101、文字列nullは403。既定はHTTPの8768・9876とも403。
  許可元に http://127.0.0.1:8768 または http://127.0.0.1:9876 を個別指定すると一致時のみ101、他方は403。
  移植時は起動に成功したカタログのHTTPポートから許可元を構築する。WSポートは独立。全許可にはしない。
- switch は一時SQLiteを2個使用し、MainWindow.switch_account と ResultDatabase.switch_storage を実行。
  UI・設定・外部取得はモック。切替前に合成画像と履歴を発行し、次の画面更新より前に再要求・再接続した。
  履歴は空辞書になったが、画像クリアの通知がなく両方で旧画像が再送された。
  切替時に旧発行元を無効にし、空のitemsを配信して表示キャッシュも破棄する対応が必要。
  A修正後に再実行し、切替中の遅延処理による再発行も別途確認する。試験側ではクリアを補わない。

### 同期発行コスト

合成履歴500行（22,440 bytes）、画像相当のbase64データ4件（174,929 bytes）。
各100回の publish 呼出時間 p50 / p95（ms）。各セルは接続0、1、4の順。送信完了時間は含まない。

|構成|履歴|画像|
|---|---|---|
|B＋C|.144/.239、.148/.255、.144/.204|.324/.472、.327/.523、.324/.429|
|A＋B＋C|.145/.238、.143/.183、.147/.232|.318/.408、.310/.420、.357/.576|
|B＋C2|.148/.246、.147/.188、.146/.223|.323/.423、.308/.342、.310/.374|
|A＋B＋C2|.145/.246、.151/.231、.144/.213|.325/.435、.322/.485、.324/.484|

いずれもJSON化100回。接続数に比例して増えない一方、接続0でも発行者が毎回負担する。
画像更新頻度と呼出スレッドへの影響を移植前に確認する。

## 再実行

Git Bash / Linux。PRの試験コードを持つリポジトリで開始。A・Cの再確認時はfetch後の完全IDを記録し、
各組合せで空のコピーを作る。下記はB単独。A＋Bなら app を取得済みのAの完全IDに変更する。
資材は個人DB・設定を含まない検証用のものに限定する。

```sh
repo=$PWD
tmp=$(mktemp -d)
b=31d6693863ebcb9442009f2508dae89d74a71e14
git fetch origin refs/pull/70/head
a=$(git rev-parse FETCH_HEAD)
app=$b
mkdir "$tmp/app"
git archive "$app" | tar -x -C "$tmp/app"
if [ "$app" != "$b" ]; then
  git diff 8a22677 "$b" | (cd "$tmp/app" && git apply -) || exit 1
fi
cp "$repo"/misc/core_pilot/candidate*.py "$tmp/app/misc/core_pilot/"
cp -R "$repo/infnotebook" "$tmp/app/"
git clone https://github.com/dj-kata/stream_helper_core.git "$tmp/core"
git -C "$tmp/core" fetch origin refs/pull/1/head || exit 1
sha=$(git -C "$tmp/core" rev-parse FETCH_HEAD)
# 過去版の再現ではここで sha を表の C または C2 の完全IDに指定
git -C "$tmp/core" checkout --detach "$sha" || exit 1
cd "$tmp/app"
unset PYTHONPATH
export UV_PROJECT_ENVIRONMENT="$PWD/.codex-venv"
uv lock --check && uv sync --locked || exit 1
py=.codex-venv/bin/python
"$py" -B -c 'import stream_helper_core.loopback_http as h, importlib.metadata as m; print(h.__file__,m.distribution("stream-helper-core").read_text("direct_url.json"))'
QT_QPA_PLATFORM=offscreen "$py" -B -m unittest -v misc.test_html_server misc.test_app_shutdown misc.test_spout_capture misc.test_random_lane_websocket misc.test_html_catalog misc.test_recognition_loop
node --test misc/test_lane_option.cjs misc/test_obs_websocket.cjs misc/test_receipt_image_selection.cjs
git -C "$repo" diff --check 8a22677 "$b"
failed=0
for mode in spout ws switch; do
  PYTHONPATH="$tmp/core/src" "$py" -B -m misc.core_pilot.candidate "$mode" --core "$tmp/core" --sha "$sha" --repo "$repo" --app "$app" || { echo "FAIL $mode"; failed=1; }
done
test "$failed" = 0
```

候補取得失敗、API不足、ID・パス不一致の場合は中断し、その候補は未実施とする。固定版を代用しない。
受信待ち試験は別途C2を展開し、各候補に対して次を実行する。

```sh
PYTHONPATH="$tmp/core/src" "$py" -B -m unittest discover -s "$C2/tests" -p 'test_spout_*.py'
```

## Windowsでの残確認

- [既存手順](README.md) の比較元をA単独、比較対象をA＋Bにする。Python・認識資材を揃え、それぞれ
  setup.py build 後に生成一式を別のソース外ディレクトリへコピー。比較スクリプトの非同梱を確認し、
  PowerShellで Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue 後に起動。
  カタログ・CSS、OBSブラウザソース、データ更新、終了・ポート解放、再起動、サイズ差を記録。配布同期はしない。
- OBS・LAN・ローカルファイルごとに実際のOriginとOriginなしの必要性を確認する。
- 受信機の再生成・送信元切替で旧解析を失効させ、世代・連番が再利用されても連結しないこと。
  core.latest_sample は未受信時Noneのプロパティ、アプリは latest_sample() のタプル。原寸から1080pへの補正はアプリで行う。
  解析ONは read_interval=0、OFFのみ15/20 Hz。5秒停止・復帰、720p→1080p、停止待ち中の終了、
  OBS先行終了とアプリ先行終了、受信待ち変動と失敗直後を確認する。
- 実機は同条件60秒×3回、p95中央値の悪化が max(0.5 ms, 基準の10%) 以内を目安にする。
  欠落・記録重複・旧データ表示・終了失敗があれば保留。
- HTTPの切り戻しは src/html_server.py、misc/test_html_server.py、pyproject.toml、uv.lock、setup.py を一括で戻す。
  候補の試験後は専用プロセス終了で固定版に戻る。製品依存の更新はcore承認・main取込み後の別PRで行う。

## D1 再確認（2026-12-19）

上記は旧A `d9fb6baf23e5315f66cd332f8b7e4885415e9815` の測定記録。
以下は更新A `81b9ed297063030b5cfc61eb15daa56018f856fd` に
B `0e0d588b27b005f022fa23ce930cc6c3b9c9cc34` の差分と切替試験パッチを適用した結果。
固定版は上表のまま。候補はC2 `78ce642c229aef5b7df5049cbc313a5282bc1bc6`。
アプリは /workspace/scratch/D1AB、候補は /workspace/scratch/C2/src/stream_helper_core から読み込んだ。
再実行は上記手順で b を今回の試験追加前のB、app を更新A、sha をC2の完全IDにし、
パッチ適用後の candidate*.py をコピーする。switch は独立したプロセスで3回実行した。

### 切替試験

旧モックは generation 引数と非同期切替に未対応で、更新Aでは初期画像の送信時点で失敗する。
更新後の試験は実際のアプリのWS送信処理を使い、空状態を試験側から補わない。

|構成|結果|
|---|---|
|B単独＋C2、旧経路|既知の失敗。履歴は空だが、再要求・再接続で旧ライバル画像を検出|
|更新A＋B、アプリ直結|3/3成功|
|更新A＋B、アプリ送信値をC2のStatePublisherへ中継|3/3成功|
|対照試験（一時コピーのみ）|旧画像を現世代として再投入すると想定どおり失敗し、旧画像を検出|

一時SQLiteとループバック実通信を使用。切替中にアプリへ新規接続して再要求し、
100 msの観測中に旧状態の送信がないことを確認した。切替後は既存接続・切替中の接続に
空画像と空履歴が届いた。旧世代の遅延更新を拒否し、再要求・再接続でも空状態を維持、
新画像・履歴の受信まで成功。各回の残留タスクは0件。
今回の統合構成では旧画像の再配信は再現しなかった。
中継試験でも切替中の接続先はアプリ。候補へ直接接続する本番移植時の受付停止・再開は未検証。

### その他の統合結果

- uv lock --check、uv sync --locked 成功。固定版とC2優先の両方で上記Python 6モジュールに
  misc.test_accounts、misc.test_review_probes を加え各67/67成功。Nodeは上記3ファイルで35/35成功。
- ws 成功。購読・初期同期・順序・Origin・超過復旧を確認。低速側の解除前に高速側が99、
  解除後に低速側も99。最大同時送信・待機各1、残留タスク0。
- spout 成功。Linux、OpenCV 4.14.0、2スレッド、1080p模擬GL、各10回予熱・100回×3試行。
  p50 / p95中央値（ms）は直接0.189 / 0.315、注入0.183 / 0.387、既定NumPy 9.654 / 10.782。
  注入経路はCPU変換の暫定目安内。製品のSpout・WSは現行経路を維持する。
- Windows配布exeのソース外起動・サイズ差、実OBSの画像消去とOrigin、実GPU受信、
  取込中の終了抑止、CSV失敗時の終了・再起動、実機60秒×3回の比較は未検証。上記Windows手順で確認する。
