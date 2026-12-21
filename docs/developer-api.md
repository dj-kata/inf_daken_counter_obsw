# 開発者向けローカル API v1

画面状態、選曲した譜面、プレー中の累積判定、保存済みリザルトを同じPC上の外部アプリから購読できます。値は打鍵カウンタの画面認識結果であり、ゲームの公式データではありません。対戦サーバーへの転送、譜面の照合、同期、勝敗判定は外部アプリの担当です。

## 有効化と接続

「基本設定」の「開発者向けAPI」で「ローカルAPIを有効にする」にチェックを入れ、保存します。既定は無効で、ポートは8769。設定保存後に反映され、無効化・ポート変更では接続を切ります。ポート競合時はAPIだけを停止し、別ポートやLANへ自動で切り替えません。

```text
ws://127.0.0.1:8769/api/v1?topics=screen,select,play,result
```

- IPv4ループバック限定・読み取り専用で、認証はありません。同じPC上の他プロセスも接続できます。ポート転送等で外部に公開しないでください。
- Originヘッダーなしのみ許可します。文字列の「null」や任意のWebページからの接続は拒否します。ブラウザーからの直接接続は対象外です。
- パスは /api/v1 のみ。topics 省略時は全4種、指定時はその選択分だけを配信します。空・未知・重複トピックや不正なパラメーターは、アプリデータを送る前に拒否します。
- 接続時と JSONテキストの {"type":"request_snapshot"} 受信時に、購読対象のスナップショットを返します。メッセージは256文字以内、再要求は0.5秒以上空けてください。設定変更・記録操作などの書込命令はありません。
- OBS表示用WebSocket（既定8767、従来の7トピック）、OBSカタログ（8768）、スマホ閲覧（8787）とは別サービスです。

### Pythonの受信例

アプリでAPIを有効にしてから、リポジトリ直下で実行します。初期状態を見るだけならゲームの起動は不要です。

```powershell
uv run --isolated --locked --python 3.12 python misc/developer_api_client.py
```

対象を絞るには `--topics play result`、ポートを変えた場合は `--port <ポート>` を追加。Ctrl+Cで終了します。

## メッセージ形式

| フィールド | 型と意味 |
|---|---|
| version | 整数。初版は1 |
| type | 文字列。screen / select / play / result |
| session_id | 不透明な文字列。起動、API再起動、アカウント切替で更新。アカウントIDではない |
| play_id | 不透明な文字列または null。同一プレーの暫定値と確定値を紐付ける。同曲リトライも別ID |
| sequence | セッション内のトピックごとに増加する整数。再送では同じ値 |
| timestamp_ms | 発行時刻。Unixミリ秒。再送で更新しない |
| data | トピック別オブジェクト |

### screen

```json
{"version":1,"type":"screen","session_id":"e381e810","play_id":null,"sequence":2,"timestamp_ms":1797734400000,"data":{"mode":"select","capture_ready":true,"layout":null}}
```

mode は init / select / option / play / result。capture_ready（真偽値）で取得不可と画面未判定を区別します。layout はプレー中のみ sp_1p_l_new 等の識別子。不明なら null です。

### select

```json
{"version":1,"type":"select","session_id":"e381e810","play_id":null,"sequence":3,"timestamp_ms":1797734400010,"data":{"music":{"title":"サンプル曲","style":"SP","difficulty":"ANOTHER","level":12,"notes":2000,"source":"select"}}}
```

music は譜面情報または null。曲名・難易度が確定できない場合や画面を離れると消去します。title、style（SP/DP）、difficulty（ANOTHER等）は文字列。level と notes は整数または null。notes は譜面の総ノーツ数です。source は select または result。

### play

```json
{"version":1,"type":"play","session_id":"e381e810","play_id":"e381e810-42","sequence":351,"timestamp_ms":1797734400123,"data":{"active":true,"valid":true,"observed_at_ms":1797734400118,"layout":"sp_1p_l_new","music":{"title":"サンプル曲","style":"SP","difficulty":"ANOTHER","level":12,"notes":2000,"source":"select"},"judge":{"pg":1020,"gr":125,"gd":12,"bd":3,"pr":8,"cb":6},"ex_score":2165,"bp":11}}
```

- active と valid は真偽値。終了時は active=false とし、リセット前の最終値を保持します。失敗時に前回値が残っていても valid=false なら有効値ではありません。
- observed_at_ms は最後に有効な判定を読んだローカル時刻（Unixミリ秒）。同じSpout受信サンプルの再利用や認識失敗では進めません。Spoutの定期読出しが成功すると、送信側の新規フレーム通知がなく画素が同一でも新しい受信サンプルになるため、この時刻が進むことだけでは送信元の映像更新を保証しません。プレー中は変化がなくても約2秒ごとに現在値を通知します。
- judge は6種の累積値（整数）。EX=2×PG+GR、BP=BD+PR。判定未取得では judge、observed_at_ms、ex_score、bp は null、正しく読んだゼロは0。中間値を受信側で加算し直さないでください。
- music は開始時の暫定譜面です。選曲を経由しないリトライでは直前の確定結果を使う場合があります。根拠がなければ null。通常更新は既存の認識周期に合わせます（約10 Hz）。
- 判定の読取失敗や、最後の新規取得から2秒未満の映像の欠落だけでは、同じプレー画面に戻ったときIDは変わりません。新規サンプルが2秒以上途切れた後にプレー画面に戻ると、古い判定・譜面・観測時刻を引き継がず、新しいAPI側IDを割り当てます。本体のプレー記録は増えません。

### result

```json
{"version":1,"type":"result","session_id":"e381e810","play_id":"e381e810-42","sequence":12,"timestamp_ms":1797734500000,"data":{"status":"confirmed","music":{"title":"サンプル曲","style":"SP","difficulty":"ANOTHER","level":12,"notes":2000,"source":"result"},"judge":{"pg":1440,"gr":390,"gd":85,"bd":10,"pr":8,"cb":6},"ex_score":3270,"bp":18,"lamp":"hard","option":{"arrange":"RANDOM","battle":false,"gauge":null,"assist":null,"flip":null,"allscratch":false,"regularspeed":false},"dead":false,"previous":{"ex_score":3200,"bp":22,"lamp":"clear"},"chart_changed":false,"confirmation_sequence":12}}
```

- status は pending（画面進入、未保存）、confirmed（保存成功）、inactive（画面離脱等）、unavailable（リザルト画面だが保存済みの値との対応を証明できない）。confirmed 以外の data の他の項目は null。未確定・不明値をゼロと同一視しないでください。
- 起動直後は判定ハッシュをバックグラウンドで初期化します。この間も画面の監視は続き、リザルトは pending のままです。完了後に現在の画面を読み直し、すでに離れた画面は保存・確定しません。初期化に失敗した場合はログを確認し、アプリを再起動してください。
- 確定値は保存時の判定・スコア・ランプ・オプションを使います。lamp・gauge は列挙値の識別子または null。arrange・assist・flip は文字列または null、battle・allscratch・regularspeed は真偽値または null。dead は途中終了の真偽値または null。previous とその項目は不明なら null。chart_changed は暫定譜面との相違で、比較できなければ null。
- play→init→result でも、映像が途切れず結果へ10秒以内に進めば同じIDを保持します。長い取得断の直後など対応不明なら play_id と chart_changed は null ですが、新規保存された結果は通知します。リザルト未到達・重複認識・選曲登録・CSV取込で確定を合成しません。
- result→init の最初の未判定までは、直前の取得サンプルとの間隔が2秒未満で、明示的な映像取得断がないことが条件です。処理の完了時刻や同じSpoutサンプルの再利用でこの期間は延びません。最初の未判定を起点に、同じ単調時計で計った1秒以内（1秒ちょうどを含む）に result へ復帰し、その間に取得不能・次の選曲・別プレー・アカウント切替を挟まなければ、同じ結果とみなします。画面外は inactive、復帰時は保留中のIDまたは確定済みの内容を復元します。確定の再表示は新しい外側の sequence を持ちますが、data.confirmation_sequence は最初の確定通知の sequence のままです。保存待ちの元の記録時刻と、未判定中の保存成功を適用する期限も同じです。未判定が続いても期限は延長しません。期限外の復帰は、過去の結果と同じものだと推測せず、元のプレーIDや確定値を引き継ぎません。保留中の元の行の再試行はそのまま続けます。期限外で同じ譜面・スコアを読み取っても、それだけでは重複と判定しません。APIを起動し直したときなど、すでに保存済みの画面でもこのセッションで照合できなければ unavailable で、DBを読み直したり再保存したりしません。
- 同じリザルトで複数の保存成功通知が重なっても、最初の確定内容と確定連番を維持します。別プレーの確定は別に配信します。保存再試行で以前のプレーが遅れて確定しても、元のIDでライブ通知されます。後続プレーの現在状態や結果スナップショットを上書きせず、再接続でも過去通知は再生しません。

## 受信側

セッションが変わったら表示をクリアし、同じセッション・トピックの連番で重複や逆行を除外してください。スナップショットや確定の再表示は表示復元に使えます。新しい勝敗として集計するのは同じ `(session_id, data.confirmation_sequence)` につき一度だけです。play_id が null でもこの組で重複を除外できます。受信例では確定の表示と再表示を区別しています。トピックをまたいだ着順は保証しません。確定値への置換は同じ session_id と play_id の組に限り、null の結果は直前プレーに推測で結び付けません。対応するプレーを確認できない確定結果は、対戦の勝敗に自動で加えないでください。別PCとの対戦はIDではなく譜面情報を照合します。

active=false、valid=false、取得不可、切断、または観測なしが一定時間（例：5秒）続いたらライブ表示を止めます。別PCとの時計同期は前提にせず、同じPCの観測時刻とローカル単調時計で失効を管理します。遅い受信者は中間更新が集約されたり切断されたりすることがあります。厳密な一度限りの到達や切断中の全結果の再配信は保証しません。アカウント切替時は接続を閉じ、古い状態と送信待ちを破棄します。

アカウント名・ID、設定、認証情報、パス、画像、ライバル情報は公開しません。通信とOrigin制御には固定版 sh_core の WebSocketServer を使用します。StatePublisher は同期エンコード・全キーのリプレイを前提とするため、購読者ゼロ時の未変換保持と再送しない遅延確定には、上限付きのアプリ側配信を使用しています。

## 後続案（F3・F4、未実装）

- **F3 集計**：期間を開始以上・終了未満とし、現行の「起動時刻から autoload_offset 時間遡る」範囲と、PC現地の当日0時〜翌日0時を区別する。graph と同じ play 行から判定6種合計・打鍵数・プレー回数、today_updates と同じ result 行から確定件数を出す。リトライ・未確定により件数が違うので、両者を加算・添字結合しない。
- **F3 曲目一覧**：確定リザルトを記録時刻と保存順で返し、同曲の複数回を保持。未確定は別系列で、曲が不明なら埋めない。日跨ぎの所属は記録時刻で決め、再起動時は現アカウントの保存済み行から再構築。保存・削除・訂正・取込・アカウント切替・日付や期間変更でキャッシュを無効化する。
- **F4 HTTP GET**：/api/v1/state、/api/v1/play、/api/v1/result はWSと同じ状態を、/api/v1/today と /api/v1/today/plays はF3の集計と一覧を返す案。sh_core の LoopbackHTTPServer と HTTPResponseHandler を候補とし、スマホHTTPの有効化やLAN公開を前提にしない。今回はHTTP待ち受けを追加しない。
