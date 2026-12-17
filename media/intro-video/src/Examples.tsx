import React from 'react';
import { AbsoluteFill } from 'remotion';
import { bestScore, exampleChart, exampleResults, exampleRivalScores, latestScore } from './songExamples';
import { CYAN, INK, LILAC, LIME, ORANGE, PAPER } from './scenes';
import { clamp, digits, enter, Eyebrow, num, pos, rise, Text, two } from './graphics';

// These are deliberately abstract information graphics, not game or application screenshots.
const white = PAPER;
const secondary = '#C3C9DA';
const dark = '#151F32';

const SongList = ({ f }: { f: number }) => (
  <>
    <Text size={36} color={white} style={{ ...pos(53, 75) }}>
      本日のプレーログ
    </Text>
    <div style={{ ...pos(53, 143), width: 950 }}>
      {exampleResults.map(({ title, chart, score, option }, i) => {
        const highlight = title === exampleChart.title ? rise(f, 46, 16) : 0;
        return (
          <div
            key={title}
            style={{
              ...enter(f, 4 + i * 5),
              position: 'relative',
              display: 'grid',
              alignItems: 'center',
              gridTemplateColumns: '75px 1fr 190px 170px',
              height: 83,
              padding: '0 22px',
              borderBottom: '2px solid #414C60',
              ...digits,
            }}
          >
            <div style={{ ...pos(0, 0), width: highlight * 950, height: 83, background: LILAC }} />
            <Text size={28} color={highlight > 0.1 ? INK : secondary} style={{ position: 'relative' }}>
              {two(i + 1)}
            </Text>
            <Text size={39} color={highlight > 0.35 ? INK : white} style={{ position: 'relative' }}>
              {title}
              <span style={{ marginLeft: 19, fontSize: 21, opacity: 0.81 }}>{chart}</span>
            </Text>
            <Text size={40} color={highlight > 0.7 ? INK : LILAC} style={{ position: 'relative' }}>
              {num(score)}
            </Text>
            <Text
              size={27}
              color={highlight > 0.94 ? INK : secondary}
              style={{ position: 'relative', textAlign: 'right' }}
            >
              {option}
            </Text>
          </div>
        );
      })}
    </div>
    <div style={{ ...pos(52, 502), ...enter(f, 58), display: 'flex', gap: 35, alignItems: 'center' }}>
      <Text size={29} color={secondary}>
        選択中の譜面
      </Text>
      <Text size={34} color={LILAC}>
        ☆{exampleChart.level}　｜　ノマゲ {exampleChart.clearRank}　　ハード {exampleChart.hardRank}
      </Text>
    </div>
  </>
);

const Playing = ({ f }: { f: number }) => {
  const lanes = [6, 1, 7, 5, 4, 2, 3];
  return (
    <>
      <Text size={36} color={white} style={{ ...pos(53, 75) }}>
        今日の合計
      </Text>
      <div style={{ ...pos(45, 129), display: 'flex', alignItems: 'baseline', gap: 27 }}>
        <Text size={127} color={LILAC} style={{ ...digits, letterSpacing: -4 }}>
          {num(17172 + Math.floor(Math.min(f, 175) * 0.48) + Math.floor(Math.min(f, 168) / 42))}
        </Text>
        <Text size={42} color={white}>
          打
        </Text>
      </div>
      <div style={{ ...pos(669, 151), ...enter(f, 13) }}>
        <Text size={29} color={secondary}>
          曲数　　スコアレート
        </Text>
        <Text size={47} color={white} style={{ ...digits, marginTop: 9 }}>
          12　　 84.5%
        </Text>
      </div>
      <div style={{ ...pos(54, 321), height: 2, width: 948, background: '#586277' }} />
      <div style={{ ...pos(54, 345), ...enter(f, 40) }}>
        <Text size={31} color={secondary}>
          RANDOM　｜　認識したレーン配置
        </Text>
        <div style={{ display: 'flex', marginTop: 25, gap: 12 }}>
          {lanes.map((n, i) => {
            const p = rise(f, 48 + [0, 5, 2, 4, 1, 6, 3][i] * 7, 9);
            return (
              <div
                key={n}
                style={{
                  width: 125,
                  height: 109,
                  display: 'grid',
                  placeItems: 'center',
                  background: p > 0.5 ? LILAC : '#303B50',
                  transform: `scaleY(${1 - 0.24 * Math.sin(Math.PI * p)})`,
                }}
              >
                <Text size={54} style={digits} color={p > 0.5 ? INK : secondary}>
                  {p > 0.5 ? n : '?'}
                </Text>
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
};

const Result = ({ f }: { f: number }) => (
  <>
    <Text size={36} color={white} style={{ ...pos(53, 75) }}>
      単曲ログ　 /　{exampleChart.title}（{exampleChart.chart}）
    </Text>
    {['今回のスコア', '自己ベスト'].map((title, i) => (
      <div key={title} style={{ ...pos(53 + i * 475, 164), ...enter(f, 5 + i * 12) }}>
        <Text size={31} color={secondary}>
          {title}
        </Text>
        <Text size={106} color={i === 1 ? LILAC : white} style={{ ...digits, letterSpacing: -3 }}>
          {num(i === 1 ? bestScore : latestScore)}
        </Text>
      </div>
    ))}
    <div style={{ ...pos(54, 395), width: 946, display: 'flex', gap: 20, alignItems: 'end' }}>
      {exampleChart.recentScores.map((n, i) => {
        const height = ((n - 2440) / 355) * 95 * rise(f, 18 + i * 3);
        return (
          <div
            key={i}
            style={{ flex: 1, height: 140, display: 'flex', flexDirection: 'column', justifyContent: 'end' }}
          >
            <div style={{ height, background: n === bestScore ? LILAC : n === latestScore ? white : '#4A5872' }} />
            <Text
              size={23}
              color={i > 5 ? white : secondary}
              style={{ ...digits, textAlign: 'center', marginTop: 8 }}
            >
              {n}
            </Text>
          </div>
        );
      })}
    </div>
  </>
);

const Stream = ({ f }: { f: number }) => {
  const which = Math.min(2, Math.floor(f / 54));
  const options = ['選曲', 'プレー', 'リザルト'];
  return (
    <>
      <div style={{ ...pos(48, 86), width: 960, display: 'flex', gap: 12 }}>
        {options.map((name, i) => (
          <div
            key={name}
            style={{
              flex: 1,
              height: 68,
              display: 'grid',
              placeItems: 'center',
              background: which === i ? LIME : '#2C3950',
            }}
          >
            <Text size={32} color={which === i ? INK : white}>
              {name}
            </Text>
          </div>
        ))}
      </div>
      <div
        key={which}
        style={{ ...pos(48, 184), ...enter(f - which * 54, 0, 15), width: 960, display: 'flex', gap: 19 }}
      >
        <div
          style={{
            width: 544,
            height: 317,
            background: '#0B101B',
            position: 'relative',
            overflow: 'hidden',
            display: 'grid',
            placeItems: 'center',
          }}
        >
          {Array.from({ length: 15 }, (_, j) => (
            <div
              key={j}
              style={{
                ...pos(j * 48 - 90, -14),
                width: 18,
                height: 374,
                transform: 'rotate(24deg)',
                background: '#182134',
              }}
            />
          ))}
          <Text size={47} color={white} style={{ position: 'relative' }}>
            ゲーム映像
          </Text>
        </div>
        <div style={{ width: 397, height: 317, background: '#2A354A' }}>
          <Text size={30} color={LIME} style={{ padding: '24px 29px 22px' }}>
            {['本日のプレーログ', '累計打鍵数', '自己ベスト'][which]}
          </Text>
          {which === 0 ? (
            exampleResults.slice(0, 3).map(({ title, score }) => (
              <div
                key={title}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  color: white,
                  fontSize: 28,
                  ...digits,
                  padding: '10px 26px',
                  borderTop: '1px solid #6B7284',
                }}
              >
                <span>{title}</span>
                <span>{num(score)}</span>
              </div>
            ))
          ) : (
            <>
              <Text size={74} color={white} style={{ ...digits, paddingLeft: 26 }}>
                {which === 1 ? num(17233 + Math.floor((f - 54) * 0.5)) : num(bestScore)}
              </Text>
              <div style={{ margin: '16px 30px 0', height: 16, background: '#46556F' }}>
                <div
                  style={{
                    height: 16,
                    width: which === 1 ? (f - 54) * 1.6 + '%' : '91%',
                    background: which === 1 ? LIME : LILAC,
                  }}
                />
              </div>
              {which === 2 && (
                <Text size={23} color={secondary} style={{ ...digits, padding: '19px 29px 0' }}>
                  {exampleChart.title} ({exampleChart.chart})
                </Text>
              )}
            </>
          )}
        </div>
      </div>
      <Text size={25} color={secondary} style={{ ...pos(49, 521) }}>
        OBS での表示例　 /　切り替えの内容は自由に設定
      </Text>
    </>
  );
};

export const Example = ({ id, f }: { id: string; f: number }) => (
  <AbsoluteFill style={{ background: dark }}>
    <div style={{ ...pos(53, 27), display: 'flex', alignItems: 'center', gap: 15 }}>
      <div style={{ background: id === 'stream' ? LIME : LILAC, width: 12, height: 12 }} />
      <Eyebrow color={secondary} style={{ fontSize: 22, letterSpacing: 1.4 }}>
        {id === 'play'
          ? '図解　 /　打鍵数・レーン配置はサンプル'
          : '図解　 /　曲名・譜面は実在、スコア・履歴はサンプル'}
      </Eyebrow>
    </div>
    {id === 'select' && <SongList f={f} />}
    {id === 'play' && <Playing f={f} />}
    {id === 'result' && <Result f={f} />}
    {id === 'stream' && <Stream f={f} />}
  </AbsoluteFill>
);

export const Scores = ({ f }: { f: number }) => (
  <>
    <Text size={33} style={{ ...pos(54, 41) }} color={INK}>
      {exampleChart.title} ({exampleChart.chart})　｜　スコア比較
    </Text>
    <div style={{ ...pos(54, 123) }}>
      {(
        [
          ['ライバル A', exampleRivalScores[0], LILAC],
          ['自分', bestScore, ORANGE],
          ['ライバル B', exampleRivalScores[1], CYAN],
        ] as const
      ).map(([name, n, color], i) => (
        <div key={name} style={{ marginBottom: 27, width: 950, ...enter(f, 5 + i * 7) }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Text size={34}>{name}</Text>
            <Text size={43} style={digits}>
              {num(n)}
            </Text>
          </div>
          <div style={{ height: 30, marginTop: 6, background: '#D8DACE' }}>
            <div
              style={{
                height: 30,
                width: ((n - 2500) / 370) * 950 * rise(f, 8 + i * 7, 26),
                background: color,
                borderRight: '6px solid ' + INK,
              }}
            />
          </div>
        </div>
      ))}
    </div>
    <div style={{ ...pos(54, 497), display: 'flex', alignItems: 'center', gap: 68 }}>
      <Text size={24} style={{ fontWeight: 600 }}>
        比較イメージ・サンプル値
      </Text>
      <Text size={35} style={enter(f, 55)}>
        ライバル A まで、あと {exampleRivalScores[0] - bestScore} 点。
      </Text>
    </div>
  </>
);

export const Mobile = ({ f }: { f: number }) => (
  <>
    <div
      style={{
        ...pos(281, -54),
        background: INK,
        width: 478,
        height: 762,
        borderRadius: 67,
        boxShadow: '21px 20px 0 #329A8E',
        transform: `rotate(${-5 + rise(f, 3, 98) * 4}deg) translateY(${42 * (1 - rise(f))}px)`,
      }}
    >
      <div
        style={{
          ...pos(17, 16),
          height: 721,
          width: 444,
          borderRadius: 50,
          background: PAPER,
          overflow: 'hidden',
        }}
      >
        <div style={{ padding: '68px 25px 24px 28px', background: INK, color: white }}>
          <Eyebrow color={CYAN}>TODAY</Eyebrow>
          <Text size={45}>プレー履歴</Text>
        </div>
        {exampleResults.map(({ title, chart, score, option }, i) => (
          <div
            key={title}
            style={{ ...enter(f, 15 + i * 7), padding: '16px 26px', borderBottom: '2px solid #D6DACE' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <Text size={30} style={digits}>
                {title}
              </Text>
              <Text size={30} style={digits}>
                {num(score)}
              </Text>
            </div>
            <Text size={21} color="#4D5971" style={{ ...digits, marginTop: 6 }}>
              {chart}　/　{option}
            </Text>
          </div>
        ))}
      </div>
    </div>
    <div style={{ ...pos(39, 98), ...enter(f, 10) }}>
      <svg width={168} height={145} viewBox="0 0 150 130">
        {[26, 52, 78].map((r, i) => (
          <path
            key={r}
            d={`M ${75 - 0.81 * r} ${100 - 0.58 * r} A ${r} ${r} 0 0 1 ${75 + 0.81 * r} ${100 - 0.58 * r}`}
            fill="none"
            stroke={INK}
            strokeWidth={12}
            opacity={0.45 + 0.55 * clamp((f - 24 - 8 * i) / 6)}
          />
        ))}
        <circle cx={75} cy={100} r={10} fill={INK} />
      </svg>
      <Text size={29} style={{ textAlign: 'center' }}>
        同じ LAN
      </Text>
    </div>
    <Text size={22} style={{ ...pos(815, 472), lineHeight: 1.6 }}>
      {'表示イメージ\nサンプル値'}
    </Text>
  </>
);
