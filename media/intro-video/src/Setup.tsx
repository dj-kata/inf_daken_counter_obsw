import React from 'react';
import { AbsoluteFill } from 'remotion';
import { CYAN, INK, LILAC, LIME, ORANGE, PAPER } from './scenes';
import { digits, enter, Eyebrow, Mark, num, Pointer, pos, rise, Tap, Text, two, UI } from './graphics';

export const Counter = ({ f }: { f: number }) => (
  <>
    <div style={{ ...pos(453, 40), ...enter(f, 6, 48), transformOrigin: '60% 65%' }}>
      <UI file="main_screen" width={552} style={{ boxShadow: '12px 14px 0 #7CAE16' }} />
    </div>
    <div
      style={{
        ...pos(42, 106),
        background: INK,
        color: PAPER,
        width: 392,
        height: 379,
        padding: '27px 30px',
        boxSizing: 'border-box',
        ...enter(f, 0, 34),
      }}
    >
      <Eyebrow color={LIME}>TODAY</Eyebrow>
      <Text size={71} style={{ ...digits, letterSpacing: -2, marginTop: 4 }}>
        {num(Math.round(17260 * rise(f, 5, 47)))}
      </Text>
      <div style={{ display: 'flex', alignItems: 'end', gap: 7, height: 108, marginTop: 13 }}>
        {[61, 82, 43, 94, 58, 54, 73, 92, 71, 55, 42, 80].map((n, i) => (
          <div
            key={i}
            style={{ height: n * rise(f, 14 + i * 3), width: 21, background: i === 11 ? ORANGE : LIME }}
          />
        ))}
      </div>
      <Text size={23} color="#C5CDDD" style={{ marginTop: 29 }}>
        集計イメージ・サンプル値
      </Text>
    </div>
  </>
);

export const Install = ({ f }: { f: number }) => {
  const steps = [
    ['ダウンロード', 'inf_daken_counter.zip'],
    ['すべて展開', 'OneDrive 同期対象外のフォルダへ'],
    ['起動', 'notes_counter.exe'],
  ];
  return (
    <AbsoluteFill style={{ padding: '40px 48px' }}>
      {steps.map(([title, desc], i) => {
        const start = i * 40 + 4;
        const p = rise(f, start, 18);
        return (
          <div
            key={title}
            style={{
              height: 171,
              display: 'flex',
              alignItems: 'center',
              gap: 33,
              borderBottom: i < 2 ? '2px solid #3F4C62' : 'none',
              ...enter(f, 2 + 5 * i),
            }}
          >
            <div
              style={{
                width: 88,
                height: 88,
                background: p > 0.5 ? ORANGE : '#384359',
                color: p > 0.5 ? INK : PAPER,
                display: 'grid',
                placeItems: 'center',
                borderRadius: 48,
              }}
            >
              <Text size={35} style={digits}>
                {two(i + 1)}
              </Text>
            </div>
            <div>
              <Text size={27} color={p > 0.5 ? ORANGE : '#BFC7D8'}>
                {title}
              </Text>
              <Text size={i === 1 ? 38 : 47} color={PAPER} style={{ ...digits, marginTop: 3 }}>
                {desc}
              </Text>
            </div>
            <div style={{ marginLeft: 'auto', opacity: p, transform: `scale(${0.5 + 0.5 * p})` }}>
              <svg width={54} height={54} viewBox="0 0 54 54">
                <path d="M5 27L20 42L50 10" fill="none" stroke={ORANGE} strokeWidth="7" />
              </svg>
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const tabs = {
  capture: {
    file: 'settings-basic-ja',
    title: '基本設定',
    scale: 1.85,
    left: 14,
    top: 0,
    focus: [24, 78, 132, 38],
    color: ORANGE,
    message: 'ゲーム画面取得は「直接取得(GDI)」を選択。',
  },
  overlay: {
    file: 'settings-overlay-ja',
    title: 'オーバーレイ',
    scale: 1.9,
    left: 0,
    top: 0,
    focus: [13, 45, 298, 37],
    color: LILAC,
    message: '「ゲーム画面へのオーバーレイを有効にする」にチェック。',
  },
  save: {
    file: 'settings-image-save-ja',
    title: '画像保存',
    scale: 1.65,
    left: 0,
    top: -80,
    focus: [23, 214, 153, 37],
    color: CYAN,
    message: '画像保存条件の初期値は「更新時のみ保存」。',
  },
  voice: {
    file: 'settings-voice-guidance-ja',
    title: '音声案内',
    scale: 1.72,
    left: 0,
    top: 0,
    focus: [23, 78, 255, 39],
    color: CYAN,
    message: '「テスト」を押すと再生を確認できます。',
  },
};

export const Settings = ({ id, f }: { id: keyof typeof tabs; f: number }) => {
  const s = tabs[id];
  const [x, y, w, h] = s.focus;
  const zoom = s.scale * (0.91 + 0.09 * rise(f, 8, 37));
  const px = s.left + x * zoom,
    py = s.top + y * zoom;
  const tx = px + zoom * (id === 'voice' ? 230 : 19);
  const ty = py + zoom * 23;
  const to = rise(f, 20, 26);
  const tap = Math.sin(Math.PI * rise(f, 47, 9));
  return (
    <>
      <div style={{ ...pos(34, 22), display: 'flex', alignItems: 'center', gap: 17 }}>
        <Mark color={s.color} size={38} />
        <Text size={28} color={PAPER}>
          ファイル　›　基本設定　›　{s.title}
        </Text>
      </div>
      <div style={{ ...pos(30, 78), width: 996, height: 406, overflow: 'hidden', background: '#EEE' }}>
        <UI file={s.file} width={1000 * zoom} style={pos(s.left, s.top)} />
        <div
          style={{
            ...pos(px, py),
            borderRadius: 9,
            width: w * zoom,
            height: h * zoom,
            boxSizing: 'border-box',
            opacity: rise(f, 30),
            border: '6px solid #EA4626',
            boxShadow: '0 0 0 2px white',
          }}
        />
        <Tap f={f - 48} x={tx} y={ty} color="#EA4626" />
        <Pointer
          x={tx + 401 * (1 - to) + 175 * rise(f, 61, 26)}
          y={ty + 145 * (1 - to) + 68 * rise(f, 61, 26)}
          scale={1 - 0.17 * tap}
        />
      </div>
      <div style={{ ...pos(34, 515), ...enter(f, 18, 12) }}>
        <Text size={30} color={s.color}>
          {s.message}
        </Text>
      </div>
    </>
  );
};

export const Catalog = ({ f }: { f: number }) => {
  // Enlarge the actual catalog item; the pointer moves from the drag target to a schematic OBS preview.
  const p = rise(f, 44, 44);
  const dx = 506 * p,
    dy = -148 * p;
  return (
    <>
      <div style={{ ...pos(32, 25), display: 'flex', alignItems: 'center', gap: 17 }}>
        <Mark color={LIME} size={38} />
        <Text size={28} color={PAPER}>
          ファイル　›　OBS用テンプレート
        </Text>
      </div>
      <div style={{ ...pos(51, 81), width: 465, height: 469, overflow: 'hidden', background: '#161C29' }}>
        <UI file="html_catalog" width={975} style={pos(-485, -141)} />
      </div>
      <div style={{ ...pos(569, 81), width: 454, height: 469, background: '#2B364A', textAlign: 'center' }}>
        <Text size={29} color={PAPER} style={{ padding: '44px 0 31px' }}>
          OBS プレビュー
        </Text>
        <div
          style={{
            margin: '0 auto',
            width: 401,
            height: 225,
            background: '#0B101B',
            overflow: 'hidden',
            position: 'relative',
            border: '2px dashed ' + (p > 0.2 ? LIME : '#6F7A8E'),
          }}
        >
          {p > 0.97 ? (
            <UI file="html_catalog" width={912} style={pos(-466, -143)} />
          ) : (
            <Text size={43} color={LIME} style={{ marginTop: 73 }}>
              ここへ
            </Text>
          )}
        </div>
        <Text size={26} color={LIME} style={{ marginTop: 35 }}>
          {p > 0.97 ? 'ブラウザソースに追加' : 'ドラッグ＆ドロップ'}
        </Text>
      </div>
      <div
        style={{
          ...pos(61, 489),
          border: '5px solid ' + LIME,
          borderRadius: 9,
          width: 445,
          height: 51,
          opacity: rise(f, 8),
        }}
      />
      {p > 0 && p < 0.98 && (
        <div
          style={{
            ...pos(84 + dx, 472 + dy),
            background: LIME,
            color: INK,
            padding: '10px 22px',
            fontSize: 28,
            fontWeight: 800,
          }}
        >
          HTML ビュー
        </div>
      )}
      <Tap f={f - 35} x={290} y={519} color={LIME} />
      <Pointer
        x={290 + dx + 235 * (1 - rise(f, 2, 28))}
        y={514 + dy - 166 * (1 - rise(f, 2, 28))}
        scale={p > 0 && p < 1 ? 0.87 : 1}
      />
    </>
  );
};
