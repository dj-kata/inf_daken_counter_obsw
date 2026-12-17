import React, { CSSProperties, ReactNode } from 'react';
import { AbsoluteFill, Img, staticFile } from 'remotion';
import { CYAN, INK, LILAC, LIME, ORANGE, PAPER, Scene } from './scenes';

export const jp = '"Noto Sans JP Variable", sans-serif';
export const latin = '"Manrope Variable", "Noto Sans JP Variable", sans-serif';
export const digits: CSSProperties = {
  fontFamily: latin,
  fontWeight: 800,
  fontVariantNumeric: 'tabular-nums',
};
export const pos = (left: number, top: number): CSSProperties => ({ position: 'absolute', left, top });
export const clamp = (t: number) => Math.max(0, Math.min(1, t));
export const rise = (f: number, start = 0, len = 15) => 1 - (1 - clamp((f - start) / len)) ** 3;
export const enter = (f: number, start = 0, y = 32): CSSProperties => {
  const p = rise(f, start);
  return { opacity: p, transform: `translateY(${(1 - p) * y}px)` };
};
export const two = (n: number) => n.toString().padStart(2, '0');
export const num = (n: number) => n.toLocaleString('en-US');

export const Mark = ({ color, size = 60 }: { color: string; size?: number }) => (
  <svg width={size} height={size * 0.73} viewBox="0 0 84 60" fill="none">
    <path d="M16 4v52 M33 4v52 M50 4v52 M67 4v52 M3 45L81 15" stroke={color} strokeWidth={9} />
  </svg>
);

export const Brand = ({ color, large = false }: { color: string; large?: boolean }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: large ? 26 : 17, color }}>
    <Mark color={color} size={large ? 82 : 56} />
    <span style={{ fontFamily: latin, fontSize: large ? 56 : 33, fontWeight: 850, letterSpacing: '-.03em' }}>
      INFINITAS 打鍵カウンタ
    </span>
  </div>
);

export const Text = ({
  children,
  size,
  color,
  style,
}: {
  children: ReactNode;
  size: number;
  color?: string;
  style?: CSSProperties;
}) => (
  <div style={{ fontSize: size, lineHeight: 1.32, fontWeight: 800, color, whiteSpace: 'pre', ...style }}>
    {children}
  </div>
);

export const Eyebrow = ({
  children,
  color,
  style,
}: {
  children: ReactNode;
  color?: string;
  style?: CSSProperties;
}) => (
  <Text size={25} color={color} style={{ ...digits, letterSpacing: 2.7, ...style }}>
    {children}
  </Text>
);

export const Pointer = ({
  x,
  y,
  color = INK,
  scale = 1,
}: {
  x: number;
  y: number;
  color?: string;
  scale?: number;
}) => (
  <svg
    width="62"
    height="76"
    viewBox="0 0 62 76"
    style={{ ...pos(x, y), transform: `scale(${scale})`, transformOrigin: 'top left' }}
  >
    <path d="M5 5L54 42L32 44L23 66Z" stroke="white" strokeWidth={5} strokeLinejoin="round" fill={color} />
  </svg>
);

export const Tap = ({ f, x, y, color }: { f: number; x: number; y: number; color: string }) => {
  const p = clamp(f / 18);
  const r = p * 86;
  return (
    <div
      style={{
        ...pos(x - r, y - r),
        width: r * 2,
        height: r * 2,
        borderRadius: '50%',
        opacity: f < 0 ? 0 : 1 - p,
        border: `${7 - 6 * p}px solid ${color}`,
        boxSizing: 'border-box',
      }}
    />
  );
};

export const UI = ({ file, width, style }: { file: string; width: number; style?: CSSProperties }) => (
  <Img src={staticFile('ui/' + file + '.png')} style={{ width, display: 'block', ...style }} />
);

// Fill a circular arc, but keep the gap open for the reading at the base.
const Meter = ({ f }: { f: number }) => {
  const p = rise(f, 0, 113);
  const hits = Math.round(17260 * (1 - (1 - clamp(f / 111)) ** 2));
  const tick = Math.min(1, (f % 12) / 6);
  return (
    <div style={{ ...pos(893, 75), width: 902, height: 902, ...enter(f, 0, 45) }}>
      <svg width={902} height={902} viewBox="0 0 902 902">
        <circle cx={451} cy={451} r={438} stroke="#394253" fill="none" strokeWidth={2} />
        <circle cx={451} cy={451} r={337} fill="#151E2F" stroke="#313A4B" strokeWidth={2} />
        {Array.from({ length: 93 }, (_, i) => {
          const angle = -140 + i * (280 / 92);
          const on = i < p * 83;
          return (
            <path
              key={i}
              transform={`rotate(${angle} 451 451)`}
              d={`M451 32v${i % 4 ? 48 : 69}`}
              strokeWidth={i % 4 ? 10 : 13}
              stroke={on ? (i < 75 ? LIME : ORANGE) : '#343D50'}
            />
          );
        })}
        <g transform={`rotate(${-140 + p * 83 * (280 / 92)} 451 451)`}>
          <path d="M433 123L469 123L451 97Z" fill={PAPER} />
        </g>
      </svg>
      <div style={{ ...pos(0, 291), width: 902, textAlign: 'center' }}>
        <Eyebrow color={CYAN} style={{ fontSize: 29, letterSpacing: 5 }}>
          TODAY / 打鍵数
        </Eyebrow>
        <Text size={161} color={PAPER} style={{ ...digits, letterSpacing: -8, lineHeight: 1.24 }}>
          {num(hits)}
        </Text>
        <div style={{ display: 'flex', justifyContent: 'center', gap: 8, alignItems: 'center', height: 88 }}>
          {Array.from({ length: 35 }, (_, i) => (
            <div
              key={i}
              style={{
                height:
                  8 +
                  (1 - tick) * 12 +
                  (f >= 111 ? 1 : 1 + 0.35 * Math.sin(f / 4)) *
                    (42 *
                      Math.abs(Math.cos(i * 1.9 + Math.min(f, 111) * 0.06)) *
                      Math.sin((i / 35) * Math.PI)),
                width: 8,
                background: i % 5 === 0 ? LILAC : LIME,
              }}
            />
          ))}
        </div>
      </div>
      <Text
        size={26}
        color="#C3CAD9"
        style={{ ...pos(0, 756), width: 902, textAlign: 'center', fontWeight: 550 }}
      >
        集計イメージ・サンプル値
      </Text>
    </div>
  );
};

export const Hero = ({ f }: { f: number }) => (
  <>
    <div style={{ ...pos(94, 77) }}>
      <Brand color={PAPER} large />
    </div>
    <div style={{ ...pos(92, 239), ...enter(f, 0, 60) }}>
      <Text size={166} color={PAPER} style={{ letterSpacing: -11, lineHeight: 1.2 }}>
        今日は、
      </Text>
      <Text size={237} color={LIME} style={{ letterSpacing: -12, lineHeight: 1.19, ...enter(f, 9, 63) }}>
        何打？
      </Text>
    </div>
    <div style={{ ...pos(102, 807), ...enter(f, 25) }}>
      <Text size={42} color={PAPER} style={{ lineHeight: 1.5 }}>
        打鍵数も、スコアも、自動で記録。
      </Text>
      <Eyebrow color="#B2BCD0" style={{ marginTop: 34 }}>
        WINDOWS 64BIT　 /　 SP + DP
      </Eyebrow>
    </div>
    <Meter f={f} />
  </>
);

export const Outro = ({ f }: { f: number }) => (
  <>
    <div style={{ ...pos(98, 82) }}>
      <Brand color={INK} large />
    </div>
    <div style={{ ...pos(90, 250), ...enter(f) }}>
      <Text size={143} color={INK} style={{ letterSpacing: -6, lineHeight: 1.23 }}>
        今日の一打を、
      </Text>
      <Text size={143} color={INK} style={{ letterSpacing: -6, lineHeight: 1.23, ...enter(f, 7) }}>
        明日の記録に。
      </Text>
    </div>
    <div style={{ ...pos(100, 765), ...enter(f, 15) }}>
      <Text size={40} color={INK}>
        GitHub Releases からダウンロード
      </Text>
      <Text size={34} color={INK} style={{ ...digits, marginTop: 22 }}>
        github.com/dj-kata/inf_daken_counter_obsw
      </Text>
      <Text size={29} color={INK} style={{ marginTop: 25, fontWeight: 550 }}>
        Windows 64bit　 /　非公式のプレー記録ツールです。
      </Text>
    </div>
    <div
      style={{
        ...pos(1252, 199),
        ...enter(f, 4, 58),
        background: INK,
        width: 550,
        border: '6px solid ' + INK,
        boxShadow: '21px 21px 0 #87AF21',
      }}
    >
      <Img src={staticFile('releases.png')} style={{ display: 'block', width: 550, height: 550 }} />
      <Eyebrow color={PAPER} style={{ textAlign: 'center', padding: '22px 0 24px' }}>
        DOWNLOAD / ZIP
      </Eyebrow>
    </div>
  </>
);

export const Ribbon = ({ f, scene }: { f: number; scene: Scene }) => {
  const remaining = scene.length - f;
  if (scene.id === 'outro')
    return <AbsoluteFill style={{ backgroundColor: INK, opacity: clamp((12 - remaining) / 11) }} />;
  if (remaining > 9) return null;
  const width = 2120 * ((10 - remaining) / 9) ** 1.7;
  return (
    <div
      style={{
        ...pos(-100, -20),
        width,
        height: 1120,
        zIndex: 2,
        backgroundColor: scene.color,
        transform: 'skewX(-8deg)',
      }}
    />
  );
};
