// Track names and chart types are real. All scores here are deliberately invented for the demo.
// Do not add user logs, account identifiers, or actual score history to the video source.
export const exampleChart = {
  title: 'ALTERNATOR',
  chart: 'SPA',
  level: 12,
  clearRank: '地力A',
  hardRank: '地力A',
  recentScores: [2534, 2650, 2617, 2730, 2728, 2676, 2789, 2734],
} as const;

export const latestScore = exampleChart.recentScores[exampleChart.recentScores.length - 1];
export const bestScore = Math.max(...exampleChart.recentScores);
export const exampleRivalScores = [2831, 2701] as const;

export const exampleResults = [
  { title: 'ALBIDA', chart: 'SPA', score: 2541, option: 'RANDOM' },
  { title: 'AA -rebuild-', chart: 'SPA', score: 2826, option: 'MIRROR' },
  { title: exampleChart.title, chart: exampleChart.chart, score: latestScore, option: 'RANDOM' },
  { title: 'Dynamite', chart: 'SPA', score: 3016, option: 'OFF' },
] as const;
