import React from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';
import { Capture, expandAt, expandFrames, slots, useCapture } from './Capture';
import { Example, Mobile, Scores } from './Examples';
import { Brand, digits, enter, Eyebrow, Hero, jp, Outro, pos, rise, Ribbon, Text, two } from './graphics';
import { frames, INK, PAPER, Scene } from './scenes';
import { Catalog, Counter, Install, Settings } from './Setup';

const feature = (id: string, f: number) => {
  if (slots.includes(id)) return <Example id={id} f={f} />;
  switch (id) {
    case 'counter':
      return <Counter f={f} />;
    case 'install':
      return <Install f={f} />;
    case 'capture':
    case 'overlay':
    case 'save':
    case 'voice':
      return <Settings id={id} f={f} />;
    case 'catalog':
      return <Catalog f={f} />;
    case 'scores':
      return <Scores f={f} />;
    case 'mobile':
      return <Mobile f={f} />;
    default:
      throw new Error('Unknown chapter: ' + id);
  }
};

const Feature = ({ scene, f }: { scene: Scene; f: number }) => {
  const { id, color, label, title, body, note } = scene;
  const clip = useCapture(id);
  const full = clip ? rise(f, expandAt, expandFrames) : 0;
  const white = ['install', 'capture', 'save', 'catalog', 'voice'].includes(id);
  const accent = white ? INK : color;
  const ink = white ? INK : PAPER;
  const secondary = white ? '#38455A' : '#C9D0E1';
  const card = ['counter', 'mobile'].includes(id) ? color : id === 'scores' ? PAPER : '#151F32';
  const lines = title.split('\n');
  const len = Math.max(...lines.map((l) => l.length));
  const size = Math.min(89, Math.floor(654 / len));
  return (
    <AbsoluteFill style={{ background: white ? PAPER : INK, color: ink }}>
      <div
        style={{
          ...pos(88, 54),
          width: 1744,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Brand color={ink} />
        <div style={{ display: 'flex', gap: 25, alignItems: 'center' }}>
          <Eyebrow color={accent}>{label}</Eyebrow>
          <div style={{ width: 3, height: 30, background: accent }} />
          <Text size={30} color={accent} style={digits}>
            {two(scene.index)}
          </Text>
        </div>
      </div>
      <div style={{ ...pos(87, 139), width: 1746, height: 2, background: white ? '#CDCFCA' : '#334056' }} />
      <div style={{ ...pos(87, 246), width: 658 }}>
        <div style={{ width: 110, height: 13, background: color, ...enter(f, 0, 14) }} />
        <div style={{ marginTop: 41 }}>
          {lines.map((l, i) => (
            <Text
              key={l}
              size={size}
              color={i === 0 ? ink : accent}
              style={{
                ...enter(f, 2 + i * 4, 35),
                lineHeight: 1.32,
                fontWeight: 900,
                letterSpacing: '-.046em',
              }}
            >
              {l}
            </Text>
          ))}
        </div>
        <Text
          size={35}
          color={secondary}
          style={{
            ...enter(f, 12),
            marginTop: 50,
            lineHeight: 1.77,
            fontWeight: 610,
            letterSpacing: '-.025em',
          }}
        >
          {body}
        </Text>
      </div>
      <div
        style={{
          ...pos(776 * (1 - full), 221 * (1 - full)),
          width: 1056 + 864 * full,
          height: 594 + 486 * full,
          color: INK,
          background: clip ? 'black' : card,
          overflow: 'hidden',
          zIndex: 1,
          boxShadow: '14px 14px 0 ' + (white ? color : card === color ? '#344057' : color),
          ...enter(f, 0, 38),
        }}
      >
        {clip ? <Capture file={clip} /> : feature(id, f)}
      </div>
      <div style={{ ...pos(88, 921), display: 'flex', alignItems: 'center', gap: 22, ...enter(f, 26, 18) }}>
        <div style={{ height: 33, width: 9, background: color }} />
        <Text size={30} color={ink} style={{ fontWeight: 650, letterSpacing: '-.01em' }}>
          {note}
        </Text>
      </div>
      <div style={{ ...pos(88, 1023), height: 6, width: 1744, background: white ? '#DADDD5' : '#344057' }}>
        <div
          style={{
            height: '100%',
            width: (1744 * (scene.from + f)) / frames,
            background: white ? INK : color,
          }}
        />
      </div>
    </AbsoluteFill>
  );
};

export const Page = ({ scene, preview }: { scene: Scene; preview?: number }) => {
  const now = useCurrentFrame();
  const f = preview ?? now;
  return (
    <AbsoluteFill
      style={{ background: scene.id === 'outro' ? scene.color : INK, fontFamily: jp, overflow: 'hidden' }}
    >
      {scene.id === 'intro' ? (
        <Hero f={f} />
      ) : scene.id === 'outro' ? (
        <Outro f={f} />
      ) : (
        <Feature scene={scene} f={f} />
      )}
      <Ribbon scene={scene} f={f} />
    </AbsoluteFill>
  );
};
