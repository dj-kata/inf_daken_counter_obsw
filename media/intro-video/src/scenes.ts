// Chapter lengths are in seconds. Each non-title scene uses four bars at 120 BPM.
export const FPS = 24;
export const DOWNLOAD = 'https://github.com/dj-kata/inf_daken_counter_obsw/releases/latest';

type Chapter = {
  id: string;
  label: string;
  color: string;
  title: string;
  body: string;
  note: string;
  seconds?: number;
};

// Keep line breaks explicit: the same copy is used with or without actual footage.
export const LIME = '#CDF748';
export const ORANGE = '#FF936C';
export const LILAC = '#B9A7FF';
export const CYAN = '#72E9D9';
export const INK = '#0D1322';
export const PAPER = '#FAF9EF';

const chapters: Chapter[] = [
  { id: 'intro', seconds: 6, label: 'INFINITAS', color: LIME, title: '今日は、何打？', body: '', note: '' },
  {
    id: 'counter',
    label: 'PLAY LOG',
    color: LIME,
    title: '自己ベストが出ない日も、\n記録に残る。',
    body: 'プレー画面の判定を読み取って、\n打鍵数やスコアを自動で記録します。',
    note: 'SP・DPに対応。1P・2P・DPを自動で判別します。',
  },
  {
    id: 'install',
    label: 'SETUP  /  INSTALL',
    color: ORANGE,
    title: 'ゲーム用PCに、\nZIPを展開。',
    body: 'GitHub Releases からダウンロード。\n展開したフォルダの中にある\n実行ファイルを起動します。',
    note: 'Windows 64bit 用。Python のインストールは必要ありません。',
  },
  {
    id: 'capture',
    label: 'SETUP  /  CAPTURE',
    color: ORANGE,
    title: 'まずは、OBSなしで\n始められる。',
    body: 'ゲームの Start → E2 で\n「判定の数リアルタイム表示」を ON。\nカウンタは初期設定のままで OK。',
    note: '画面の認識は 1920 × 1080 が基準。1曲プレーして打鍵数の変化を確認。',
  },
  {
    id: 'overlay',
    label: 'OVERLAY  /  SETUP',
    color: LILAC,
    title: 'ゲーム画面に、\n記録を重ねる。',
    body: '「オーバーレイ」を有効にして、\n表示したい項目を選びます。\n最後に「OK」で保存。',
    note: 'ゲームはウィンドウ表示、またはボーダーレス表示で。',
  },
  {
    id: 'select',
    label: 'OVERLAY  /  SELECT',
    color: LILAC,
    title: '次は、\nどの曲にする？',
    body: '選曲中に、今日のプレーログを\nそのまま見返せます。\n非公式難易度も選曲の参考に。',
    note: '選曲画面  ｜  本日のプレーログ・非公式難易度',
  },
  {
    id: 'play',
    label: 'OVERLAY  /  PLAY',
    color: LILAC,
    title: 'プレー中も、\n打鍵数が増える。',
    body: '今日の合計を画面の隅に表示。\nRANDOMレーン認識を使えば、\n判別できた配置も確認できます。',
    note: '配置認識は SP・Spout 用。テンプレートを設定し、正規か MIRROR で譜面を事前登録。',
  },
  {
    id: 'result',
    label: 'OVERLAY  /  RESULT',
    color: LILAC,
    title: 'あと何点で、\n自己ベスト？',
    body: 'リザルト画面には、\nこの曲のプレー履歴と\n自己ベストをまとめて表示。',
    note: 'リザルト画面  ｜  単曲ログ・自己ベスト・BPI',
  },
  {
    id: 'save',
    label: 'RESULT IMAGES',
    color: CYAN,
    title: '更新した瞬間を、\n自動で保存。',
    body: 'スコア・クリアランプ・BPの\nどれかを更新すると画像を保存。\n毎回保存する設定も選べます。',
    note: 'ライバル欄はモザイクやカットで隠せます。手動保存は F6 キー。',
  },
  {
    id: 'catalog',
    label: 'OBS  /  HTML',
    color: LIME,
    title: '配信には、\nHTMLビューを。',
    body: '「OBS用テンプレート」を開き、\n使いたい表示を選択。\nOBSのプレビューへドラッグします。',
    note: 'ゲーム上のオーバーレイとは別の機能です。配信中は打鍵カウンタも起動しておきます。',
  },
  {
    id: 'stream',
    label: 'OBS  /  CONTROL',
    color: LIME,
    title: '選曲から結果まで、\n配信画面も連動。',
    body: 'ゲームの進行に合わせて、\nOBSのシーンやソースの表示を\n自動で切り替えられます。',
    note: 'OBS 28 以降で WebSocket 接続を設定し、「ファイル」→「OBS制御設定」で動作を指定。',
  },
  {
    id: 'scores',
    label: 'SCORE VIEWER',
    color: ORANGE,
    title: 'あの曲、\nどこまで伸びた？',
    body: 'レベルや曲名で検索すると、\n自己ベストと過去の記録を一覧に。\n登録したライバルとも比較できます。',
    note: '「ツール」→「スコアビューワ起動」から、気になる曲を選択。',
  },
  {
    id: 'voice',
    label: 'VOICEVOX',
    color: CYAN,
    title: 'ベスト更新を、\n声でお知らせ。',
    body: 'VOICEVOXを別途起動して、\n「音声案内」で聞きたい項目を選択。\n話者や音量も調整できます。',
    note: 'RANDOMレーン認識を設定すると、バスの位置や割れも読み上げられます。',
  },
  {
    id: 'mobile',
    label: 'MOBILE',
    color: CYAN,
    title: 'ひと息ついたら、\nスマホで振り返る。',
    body: '同じLANに接続したスマホで、\nメイン画面の「スマホ閲覧URL」へ。\nスコアや履歴を手元で確認できます。',
    note: '「基本設定」→「追加設定」でスマホ連携を有効に。利用中は打鍵カウンタの起動が必要です。',
  },
  {
    id: 'outro',
    label: 'DOWNLOAD',
    color: LIME,
    title: '今日の一打を、\n明日の記録に。',
    body: '',
    note: '',
  },
];

let next = 0;
export const scenes = chapters.map((c, i) => {
  const from = next;
  const length = (c.seconds ?? 8) * FPS;
  next += length;
  return { ...c, from, length, index: i };
});
export const frames = next;
export type Scene = (typeof scenes)[number];
