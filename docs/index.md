# INFINITAS打鍵カウンタ

beatmania IIDX INFINITASのプレー画面から、打鍵数やスコアを記録するツールです。
SP・DP（1P・2P・DPを自動判別）に対応し、OBSへの情報表示やスマホでのスコア確認にも使えます。
画面に表示された判定を画像処理で読み取り、プレー中の打鍵数や判定の内訳を集計します。

主な機能

- 詳細なプレーログの記録（自己ベスト更新がないプレー、Double Battle、速度変更時も対象）
- リザルト画像の自動保存
    - ライバル欄のカット・ぼかし
    - 詳細ビューの重畳
- 配信向け機能
    - 各種情報を表示するオーバーレイ
    - OBSの自動制御
- VOICEVOX連携による各種アナウンス
    - リザルト保存時
    - レーン配置に関する大まかな情報(バス位置、割れなど)
- 簡易的なライバル機能
    - 他の打鍵カウンタユーザのスコアやACのスコアをライバルとして表示
- ゲーム画面上に情報を表示するオーバーレイ機能
    - その日の合計打鍵数
    - (選曲画面)その日のプレーログ、選択中の譜面のプレー回数・最終プレー日時、非公式難易度
    - (リザルト画面)その曲のプレーログや自己ベスト
    - (プレー画面)レーン配置

![打鍵カウンタを利用した配信画面の例](images/whole_sample.png)
![自動保存されるリザルト画像の例](images/result_sample.png)
![メイン画面の例](images/main_screen.png)

[配信での動作例（YouTube）](https://youtu.be/6oGS0dvHhGQ)

## 打鍵カウンタの導入方法

- [通常の手順](install.md) — 初めて使う場合のダウンロード・起動・画面取得の確認。
- [ゲーム画面の取得](capture.md) — 直接取得・Spout・OBS WebSocketの使い分けと設定。

PC上で読み取るデータや、ネットワークに送る内容については [データと通信・セキュリティ](security.md) を参照してください。

## 便利な機能を使いたい場合
| 機能 | できること |
| --- | --- |
| [リザルト画像の保存](image-save.md) | 自動保存、ライバル欄の加工、統計情報の追加 |
| [OBS向け情報表示](obs-views.md) | プレーログ、ノーツ数グラフ、ライバル比較などを配信画面に表示 |
| [開発者向けローカルAPI v1](developer-api.md) | 自作アプリでライブEXスコアや確定結果を受け取る。リアルタイム対戦の構成例とPython受信例 |
| [ゲーム画面へのオーバーレイ](settings.md#overlay) | レーン配置・単曲ログ・本日のプレーログなどをゲーム画面上に直接表示 |
| [音声案内](settings.md#voice-guidance) | VOICEVOXで起動・終了、配置、自己ベスト更新などを読み上げ |
| [OBS自動制御](obs-control.md) | ゲーム画面に合わせたソースの表示切り替えやシーン切り替え |
| [HTTPサーバ（スマホ連携）](mobile.md) | 同じLANのスマホからスコアの確認やリザルト画像の結合 |
| [スコアビューワ](score-viewer.md) | 自己ベストの検索、プレー履歴の確認・削除、ライバルとの比較 |
| [ライバル登録](rivals.md) | Google DriveのCSVを登録し、スコアを比較 |
| [公式CSV・複数アカウント・バックアップ](data-management.md) | 公式CSVの取り込み、打鍵カウンタの内部アカウント切り替え、バックアップと復元 |
| [その他の機能](features.md) | 成果の投稿、自己ベスト登録、難易度表、RANDOM配置認識 |

必要に応じて以下も参考にしてください。
- [打鍵カウンタv2から移行する場合に必要な手順](migration-v2.md) — 必要に応じて参照してください。設定・プレーログの引き継ぎとHTMLの入れ替えなど。
- [設定画面で設定できること](settings.md) — 基本設定の各タブと初期値を確認できます。
画像保存、スマホ連携、ライバル登録など、目的ごとの手順にも移動できます。

## 関連アプリ

- [INFINITAS PLAYBOOK](https://infinitas-playbook-beta.pages.dev/)：プレーログの確認、各種難易度表の表示
- [Track Browser](https://sites.google.com/view/track-browser/home)：スマホからのリザルト確認
- [Otoge Input Viewer](https://github.com/dj-kata/otoge_input_viewer)：鍵盤・スクラッチ入力の可視化と集計。[打鍵カウンタとの連携方法](features.md#otoge-input-viewer)

## ダウンロード・更新情報

- [最新版のReleaseページ](https://github.com/dj-kata/inf_daken_counter_obsw/releases/latest)
- [バージョンごとの更新情報](releases.md)

## 利用・クレジット

非営利・営利を問わず配信などに利用できます。ライセンスは
[Apache License 2.0](https://github.com/dj-kata/inf_daken_counter_obsw/blob/main/LICENSE)です。
配信でのクレジット表記は必須ではありません。記載する場合は、次を使えます。

```text
INFINITAS打鍵カウンタ
https://github.com/dj-kata/inf_daken_counter_obsw
```

使用しているOSS:

- [inf-notebook](https://github.com/kaktuswald/inf-notebook)（曲名認識・リザルト情報取得）
- [RandomLaneAnalysis_OCR](https://github.com/yuki-RAI01/RandomLaneAnalysis_OCR)（レーン配置認識）

作者の連絡先は [X（@cold_planet_）](https://x.com/cold_planet_) です。バグ報告や要望については[Issues](https://github.com/dj-kata/inf_daken_counter_obsw/issues)を利用してください。
