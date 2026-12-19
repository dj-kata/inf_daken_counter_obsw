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
