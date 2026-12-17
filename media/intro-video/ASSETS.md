# 素材メモ

- `public/ui/` はこのリポジトリの [公式マニュアル用画像](https://github.com/dj-kata/inf_daken_counter_obsw/tree/4539f25ab698adf7730c176f9bc53d37371d104e/docs/images) から、メイン画面・基本設定・オーバーレイ・画像保存・音声案内・HTMLカタログをそのまま複製。プロジェクトフォルダ単体でも使えるようにしています。設定項目に合わせて動画側で拡大・強調を行っています。
- 機能の説明は [導入方法](https://dj-kata.github.io/inf_daken_counter_obsw/install/)、[設定画面](https://dj-kata.github.io/inf_daken_counter_obsw/settings/)、[OBSのHTMLビュー](https://dj-kata.github.io/inf_daken_counter_obsw/obs-views/)、[自動制御](https://dj-kata.github.io/inf_daken_counter_obsw/obs-control/)、[スコアビューワ](https://dj-kata.github.io/inf_daken_counter_obsw/score-viewer/)、[スマホ連携](https://dj-kata.github.io/inf_daken_counter_obsw/mobile/) を参照。
- QRコードは `https://github.com/dj-kata/inf_daken_counter_obsw/releases/latest` 用に作成。解析・転送サービスは使用していません。
- カウンタ、グラフ、スマホ、オーバーレイや配信の図解は React と SVG によるオリジナルで、図解の曲名・譜面は実在します。ALTERNATOR (SPA) の難易度は [リポジトリの公開曲データ](https://github.com/dj-kata/inf_daken_counter_obsw/blob/4539f25ab698adf7730c176f9bc53d37371d104e/songinfo.infdc) に基づきます。スコア・リザルト履歴・配置・集計値は説明用のサンプルであり、元のデータベースや個人のプレー記録は同梱していません。ゲーム映像、ゲーム音源、VOICEVOX 合成音声を本プロジェクトには含めていません。
- フォントは npm の `@fontsource-variable/manrope` と `@fontsource-variable/noto-sans-jp` からバンドルします。SIL Open Font License 1.1 の本文は [Manrope](licenses/OFL-Manrope.txt)、[Noto Sans JP](licenses/OFL-Noto-Sans-JP.txt) を参照。
- BGM「Tap / Return」はこの動画用のオリジナル曲。サンプルや外部の楽曲を使わず、波形とノイズから合成しています。通常は同梱のMP3だけで編集・書き出しが可能です。曲を変更する場合のみ、アプリ本体とは別の Python 環境に NumPy と SciPy を用意し、FFmpeg を PATH 上に置いて、このディレクトリで `python tools/score.py` を実行します。生成される `score.wav` は作業用で、`public/score.mp3` が更新されます。
