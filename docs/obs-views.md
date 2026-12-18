# OBS向けHTMLビューの利用方法

打鍵カウンタに同梱されたHTMLで、本日のプレーログ、単曲の履歴、ノーツ数などを表示できます。
Chromeなどのブラウザで直接開くことも、OBSの「ブラウザ」ソースとして配信・録画へ載せることもできます。
これらのビューは打鍵カウンタ起動中にしか動かない点に注意しておきます。

INFINTIASのゲーム画面へ直接重ねる場合は、[ゲーム画面へのオーバーレイ](settings.md#overlay)を使ってください。
各ビューを配信・録画画面に入れるためには以下の手順からOBSへHTMLビューを追加してください。

## OBSにビューを追加する

「ファイル」→「OBS用テンプレート」を開くと、
各ビューの表示例と推奨サイズをカタログで確認できます。

使いたいビューの「ここをOBSへD&D」をOBSのプレビューへドラッグすると、
`infdc_` で始まる名前のブラウザソースとして追加されます。
D&Dで追加したブラウザソースは、打鍵カウンタが起動中の間だけ表示できます。

テンプレート配信用ポートの初期値は **8768** です。
ポートが使用中の場合や番号を変更したい場合は、カタログ上部で固定ポートを指定して「適用」を押します。
設定した番号は次回起動時も使用され、自動的に別のポートへ切り替わることはありません。

![OBS用テンプレート画面](images/html_catalog.png)


手動で追加する場合は、次の手順を使います。

1. OBSの「ソース」の「＋」から「ブラウザ」を追加します。名前は分かりやすいもので構いません。
2. 「ローカルファイル」を有効にして、アプリの `template` フォルダにあるHTMLを選びます。
3. 下の一覧を参考に「幅」「高さ」を設定します。
4. パラメーターを変える場合は「カスタムCSS」に追記します。
5. ゲームをプレーし、ビューの内容が更新されることを確認します。

例えば、本日のプレーログなら `template/today_result.html` を選び、幅1920・高さ1080から調整します。
切れてしまう場合はブラウザソース自体の幅・高さを広げてから、OBS上で拡大縮小やトリミングをしてください。

主なHTMLビューは、打鍵カウンタの「データ表示用port」（初期値 **8767**）からデータを受け取ります。
**OBS WebSocketの接続設定は、ビューを表示するだけであれば不要です。**
ソースの表示・非表示やシーンをゲーム画面に合わせて切り替える場合は、[OBS自動制御](obs-control.md)から設定してください。

OBSを先に起動し、D&Dで追加したビューが空白のままの場合は、打鍵カウンタの起動後にブラウザソースを再読み込みしてください。
複数のビューが更新されない場合は、ローカルファイルに指定しているHTMLも最新版に揃え、配信・録画を終了してからOBSを再起動してください。

## 使えるビュー

サイズは目安として設定していますが、配信レイアウトに合わせて調整してください。

| ファイル（`template/` 内） | 内容 | 幅×高さの目安 |
| --- | --- | --- |
| [`whole_layout.html`](#whole-layout) | 配信画面風のレイアウト | 1920×1080 |
| [`history_cursong.html`](#history) | 現在の曲のプレー履歴 | レイアウトに合わせて調整 |
| [`rival.html`](#rival) | 現在の曲のライバル比較 | レイアウトに合わせて調整 |
| [`result_rival_images.html`](#result-rival-images) | リザルトの自分・ライバルの画像 | 1920×1080 |
| [`today_result.html`](#today-result) | 本日のプレーログ | 1920×1080 |
| [`today_stats.html`](#today-stats) | 打鍵数・レベル別の統計とプレーログ | 2600×2200 |
| [`today_receipt.html`](#receipt) | 本日の成果をレシート形式で表示 | 1500×1500 |
| [`graph.html`](#graph) | ノーツ数のグラフ | 500×250 |
| [`random_lane.html`](#random-lane) | SPのレーン配置 | 500×115 |
| `option.html` | 現在のオプション | レイアウトに合わせて調整 |
| `all_info.html` | 履歴・ライバル・グラフ・レシートの複合表示 | レイアウトに合わせて調整 |
| `column_log_cur_graph.html` | プレーログ・単曲履歴・グラフの横並び | レイアウトに合わせて調整 |

`mobile_score_viewer.html` は[スマホ連携](mobile.md)用です。ブラウザソースへの直接指定には使いません。

## 配信画面風ビュー {#whole-layout}

`whole_layout.html` は、時計・オプション・ライバル・履歴・グラフなどをまとめた1920×1080のビューです。
OBSでこのブラウザソースより下にゲーム映像などを置くときれいに重ねられます。

「基本設定」→「画像保存」で[自分とライバルの画像を登録](image-save.md#rival-images)し、「OBS用に画像をWebSocketで配信する」をONにすると、左上のゲーム枠内に画像が自動で重なります。
ゲーム映像は縦横比を16:9に保ち、枠の内側に収まるよう中央に合わせてください。
ブラウザソースが1920×1080で初期設定の場合、ゲーム映像の左上はソースの左上から右に約21px、下に12px、大きさは約1570×883pxが目安です。
`--game-width` で枠の幅を変更すると画像も追従します。OBS側のゲーム映像は枠に合わせて調整してください。
すでに「リザルトのライバル画像」を別のソースとして追加している場合は、二重表示を防ぐため、そのソースを非表示にしてください。

Otoge Input Viewer(OIV)を同じPCで併用している方向けに、HTMLカタログの配信画面レイアウトで打鍵ディスプレイ用のビューも有効化できます。(SPのみ。`OIV`の箇所から表示したいプレイサイドを選択してください。)
統計情報はリリース・密度グラフと打鍵数を表示する形式で固定され、OIVの標準WebSocketポート8765へ接続します。
打鍵ディスプレイ表示が不要な場合は`なし`を選択してください。

埋め込まれた単曲履歴と本日結果のオプション欄は、カタログの
`履歴表示: オプション名／レーン配置`で選択できます。

![配信画面風ビューの表示例](images/wiki/view-whole-layout.png)

```css
:root {
    --color-bg: #000;
    --enable-flash: 1;
    --flash-hh: 23;
    --flash-mm: 56;
}
body {
    --show-lane-numbers: 1;
}
```

`--color-bg` は背景色です。`--enable-flash: 1` で、時計が指定時刻に光る演出を有効にします（初期値は `0`）。
時・分は `--flash-hh` と `--flash-mm` に指定します。
`--show-lane-numbers: 1` は、埋め込んだ単曲履歴と本日結果にレーン番号を表示します。

## 単曲のプレーログ {#history}

`history_cursong.html` は、現在の曲の履歴を表示します。
BEST情報行の `PLAY COUNT` 列にある `INFDC` は打鍵カウンタ内に保存されたプレー回数、`CSV` は
公式プレーデータCSVを最後に取り込んだ時点のプレー回数です。公式CSVを未取込の譜面では
`CSV` を表示しません。
表示サイズは配信レイアウトに合わせて調整してください。

![単曲履歴の表示例](images/history_cursong.png)

RANDOMなどのオプション表示をレーン番号表示へ切り替える場合は、[共通のレーン番号設定](#lane-numbers)を指定します。
表示行数の初期値は `--max-rows: 20` です。

## リザルトのライバル画像 {#result-rival-images}

「基本設定」→「画像保存」で[自分とライバルの画像を登録](image-save.md#rival-images)し、「OBS用に画像をWebSocketで配信する」をONにします。
リザルトの「RIVAL」欄が見えている間だけ、該当する行の右端に画像が表示されます。ゲーム映像上の名前は隠れません。

[配信画面風ビュー](#whole-layout)を使う場合は、追加のブラウザソースは不要です。
独自のレイアウトでは「OBS用テンプレート」から「リザルトのライバル画像」を追加し、ゲーム映像より上に配置します。
ブラウザソースは1920×1080に設定し、OBS上でゲーム映像の位置と大きさに合わせてください。

## ライバル欄ビュー {#rival}

`rival.html` は、[ライバル登録](rivals.md)したCSVと現在の曲を比較します。

![ライバル欄ビューの表示例](images/wiki/view-rival.png)

曲名などのヘッダーを表示したい場合は、次を設定します。初期値は `0`（非表示）です。

```css
:root {
    --enable-header: 1;
}
```

## 本日のプレーログ {#today-result}

`today_result.html` は、本日の結果を一覧表示します。
幅1920・高さ1080を目安にし、必要な行数に合わせて高さを調整します。

![本日のプレーログの表示例](images/wiki/view-today-result.png)

```css
:root {
    --show-bp: 1;
    --show-best-delta: 1;
    --bpi-min: -15;
    --filter-mode: updates_only;
}
body {
    --show-lane-numbers: 1;
}
```

| 設定 | 意味・初期値 |
| --- | --- |
| `--show-bp` | `1` でミスカウントを表示。初期値 `0` |
| `--show-best-delta` | `1` で自己ベストとの差分を表示。初期値 `1` |
| `--bpi-min` | BPIで絞り込む場合の最低値。初期値 `-15` |
| `--filter-mode` | 表示対象。初期値 `all` |
| `--max-rows` | 表示行数。初期値 `27` |

`--filter-mode` は `all`（全件）、`updates_only`（更新した曲）、
`bpi_only`（指定BPI以上）、`updates_or_bpi`（更新または指定BPI以上）から選べます。
表示する過去ログの範囲は、アプリ側の[本日の成果に含めるオフセット](settings.md#additional)でも調整できます。

## 統計情報ビュー {#today-stats}

`today_stats.html` は、ノーツ数・レベル別統計と本日の結果をまとめて表示します。
幅2600・高さ2200が目安です。

![統計情報ビューの表示例](images/wiki/view-today-stats.png)

以下は初期設定と同じ値の例です。

```css
:root {
    --notes-graph-days: 7;
    --show-bp: 1;
    --show-best-delta: 1;
    --filter-mode: all;
    --stats-levels: sp11,sp12;
    --lv-stats-position: left;
    --playlog-page: result;
    --receipt-top-bpi-count: 10;
    --receipt-sections: bpi,rank,score,lamp,bp;
    --receipt-hide-zero-pre-score: 1;
    --monthly-notes-count: 3;
    --period-notes-unit: k;
    --monthly-notes-label-color: #aaddff;
    --monthly-notes-value-color: #ffbb77;
    --yearly-notes-label-color: #aaddff;
    --yearly-notes-value-color: #ff77ff;
}
```

| 設定 | 用途 |
| --- | --- |
| `--notes-graph-days` | ノーツ数グラフに表示する日数 |
| `--show-bp` / `--show-best-delta` | BP・自己ベストとの差分の表示 |
| `--filter-mode` | 右側のプレーログの絞り込み。値は[本日のプレーログ](#today-result)と共通 |
| `--stats-levels` | レベル別統計の対象。`sp11,dp10` のようにカンマ区切り |
| `--lv-stats-position` | レベル別統計の位置。`left` または `bottom` |
| `--playlog-page` | 右側を `result`（プレーログ）または `receipt`（成果レシート）にする |
| `--receipt-top-bpi-count` | レシートのTop BPI曲数 |
| `--receipt-sections` | レシートの表示項目と順序 |
| `--receipt-hide-zero-pre-score` | `1` で、それまでのスコアが0だった曲をスコア更新欄から除外 |
| `--monthly-notes-count` | 月間ノーツ数を何か月分表示するか |
| `--period-notes-unit` | `raw` はノーツ数をそのまま、`k` はキロ単位で表示 |
| `--monthly-notes-label-color` / `--monthly-notes-value-color` | 月間ノーツ数のラベル色・数字色 |
| `--yearly-notes-label-color` / `--yearly-notes-value-color` | 年間ノーツ数のラベル色・数字色 |

`--playlog-page: receipt` に変えると、右側を成果レシートにできます。
この場合は幅2000・高さ2200も目安になります。

![右側をレシートにした統計情報ビュー](images/wiki/view-stats-receipt.png)

## 本日の成果レシート {#receipt}

`today_receipt.html` は、本日の更新などをレシート形式で表示します。
幅1500・高さ1500を目安に、項目数に合わせて調整します。

![本日の成果レシートの表示例](images/wiki/view-receipt.png)

```css
:root {
    --top-bpi-count: 10;
    --sections: bpi,rank,score,lamp,bp;
    --hide-zero-pre-score: 1;
}
```

`--top-bpi-count` はTop BPIの曲数、`--sections` は表示項目と順序です。
`bpi`・`rank`・`score`・`lamp`・`bp` から必要なものをカンマ区切りで指定します。
`--hide-zero-pre-score: 1` は、それまでのスコアが0だった曲をスコア更新欄から除きます。

## ノーツ数グラフ {#graph}

`graph.html` はノーツ数の推移を表示します。幅500・高さ250を目安にしてください。

![ノーツ数グラフの表示例](images/wiki/view-graph.png)

## RANDOMレーン配置ビュー {#random-lane}

`random_lane.html` は、SPのレーン配置を番号・鍵盤色で表示します。幅500・高さ115が目安です。
利用のためには、[配置認識](features.md#random-lane)設定も行う必要があります。
カタログから追加する場合は「常時表示」と「プレー中のみ」を選択できます。(初期値は「常時表示」)

![レーン配置ビューの表示例](images/wiki/view-random-lane.png)

```css
:root {
    --show-when-idle: 1;
}
```

初期値 `0` はプレー中の配置・部分配置を表示し、`1` は最後の配置を常時表示します。
カタログから追加した場合はURLの`show_when_idle`指定がこのCSS設定より優先されます。
未取得のまま常時表示を有効にした場合は、灰色の枠7つを表示します。
このビューは履歴・グラフと同じWebSocketサーバーから配置状態を受信します。`random_lane_state.js` は使用しません。
接続先は他のビューと同じ `out/websocket.css`、またはURLの `websocket_host`・`websocket_port` で指定できます。切断時は自動再接続し、最新状態を受信します。
別PCから利用する場合は、`websocket_host` にアプリを実行しているPCのアドレスを指定してください。HTMLと併せて `lane_option.js`・`lane_option.css` も必要です。

## プレーログにおいてレーン番号で表示する {#lane-numbers}

`history_cursong.html`・`today_result.html`・`whole_layout.html` で指定できます。

```css
body {
    --show-lane-numbers: 1;
}
```

初期値 `0` はオプション名、`1` は認識できたレーン番号を表示します。
正規・MIRRORは固定配置、RANDOM・R-RANDOMは保存された配置を使い、配置不明時はオプション名を表示します。
一部だけ認識できた場合は、分かった数字・鍵盤色だけを表示します。
数字不明の鍵盤には文字を出さず、色も不明なら灰色になります。
部分配置もリザルトに保存されます。v2用の `template/v2/history_cursong.html` でもこの設定が使えます。
`random_lane.html` はこの切り替えに関係なく配置を表示します。

## HTMLをカスタマイズする場合

アップデートで `template` 内のHTMLが更新されるため、直接編集する場合はフォルダを一式コピーしてから編集してください。
子HTML・JavaScript・CSS・フォントを参照するビューもあるので、HTML単体ではなくフォルダ構成を保ちます。
`random_lane.html` も `lane_option.js`・`lane_option.css` を使うため、一緒にコピーしてください。

### 作者の配信で使ったカスタマイズ例 {#creator-layout-examples}

- [配信での表示例（YouTube・第335回）](https://www.youtube.com/watch?v=lrTXYUwApGM)
- [配信で使ったHTML一式（GitHub Gist）](https://gist.github.com/dj-kata/32d44e0fb8c6329bf0fae833ff3bf67c)
- [23:56に光る時計のサンプル（GitHub Gist）](https://gist.github.com/dj-kata/9dc81e093bb50c662b7bd8dedce11c06)

HTML一式は旧版の配信で使った例です。現行版へそのまま入れ替えるのではなく、見た目の参考にしてください。
使い始めるときは、現行版に同梱されている `template` を使います。

## 別PCのOBSに表示する {#remote-pc}

配信用PCとゲーム用PCを分ける構成にも対応しています。打鍵カウンタをINFINITAS用PCで動かし、配信側PCのOBSに表示できます。
配信側にも `template` フォルダを一式コピーし、OBSにHTMLを指定します。

カスタムCSSで、**打鍵カウンタが動いているPC**のLAN内IPアドレスとデータ表示用ポートを指定します。

```css
:root {
    --websocket-host: "192.168.0.10";
    --websocket-port: 8767;
}
```

アプリ側で「データ表示用port」を変えた場合は、HTML側も同じ値にします。
変更後は打鍵カウンタを再起動し、OBSのブラウザソースも再読み込みしてください。
同じLANからそのポートへ接続できるよう、Windowsのファイアウォールでも通信を許可してください。
複数のビューを組み合わせたHTMLでは、子のHTMLも参照するためフォルダ構成を保ってください。
`random_lane.html` の配置情報もWebSocket経由で受信できます。一部の複合ビューが読むローカルファイルは、この接続先指定だけでは転送されません。

## 自作HTMLの購読設定

同梱の各ビューは必要なデータだけを購読します。自作HTMLでも、例えば `ws://127.0.0.1:8767/?topics=graph,today_stats` でグラフと統計を受け取れます。ホストとポートは使用環境に合わせてください。

指定できる種類は `graph`、`option`、`today_updates`、`history_cursong`、`today_stats`、`random_lane`、`rival_images` です。従来どおり指定を省略すると全種類を受け取れます。空欄、未知の種類、複数の `topics` パラメーターは接続を終了します。

接続時と `{"type":"request_snapshot"}` 送信時に購読中の最新状態を受け取れます。配信が混雑すると途中の更新を省略することがあります。送信が2秒間停滞した接続は切断されるため、再接続時に最新状態を反映してください。

## トラブルシューティング

- 打鍵カウンタが起動中で、ゲーム画面を取得できているか確認します。
- OBSの「ローカルファイル」が、現在使っているアプリのHTMLを指しているか確認します。
- 表示の幅・高さが小さすぎないか、CSSの絞り込み条件で全件が隠れていないか確認します。
- v2のHTMLを使っている場合は、[v3のHTMLに入れ替えます](migration-v2.md#replace-html)。
- 別PCで表示する場合は、IPアドレス・ポートとファイアウォールを確認します。
