import React from 'react';
import { Audio, Composition, Freeze, Sequence, registerRoot, staticFile, useCurrentFrame } from 'remotion';
import '@fontsource-variable/noto-sans-jp/index.css';
import '@fontsource-variable/manrope/index.css';
import { Page } from './Page';
import { FPS, frames, scenes } from './scenes';

const Movie = () => (
  <>
    <Audio src={staticFile('score.mp3')} volume={0.8} />
    {scenes.map((scene) => (
      <Sequence key={scene.id} name={scene.label} from={scene.from} durationInFrames={scene.length}>
        <Page scene={scene} />
      </Sequence>
    ))}
  </>
);

const Checkpoints = () => {
  const scene = scenes[useCurrentFrame()];
  return (
    <Freeze frame={0}>
      <Page key={scene.id} scene={scene} preview={Math.round(scene.length * 0.68)} />
    </Freeze>
  );
};

const dimensions = { width: 1920, height: 1080, fps: FPS };
const Root = () => (
  <>
    <Composition {...dimensions} id="DakenCounter" component={Movie} durationInFrames={frames} />
    <Composition {...dimensions} id="Checkpoints" component={Checkpoints} durationInFrames={scenes.length} />
  </>
);
registerRoot(Root);
