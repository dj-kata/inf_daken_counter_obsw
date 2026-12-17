import React, { useEffect, useState } from 'react';
import {
  getRemotionEnvironment,
  getStaticFiles,
  Img,
  OffthreadVideo,
  staticFile,
  watchStaticFile,
} from 'remotion';

// Derive filenames from a single slot name. Only the first matching extension is used.
const extensions = ['mp4', 'webm', 'png', 'jpg', 'jpeg', 'webp'];
const paths = (slot: string) => extensions.map((ext) => `captures/${slot}.${ext}`);
const match = (slot: string) => {
  if (!slots.includes(slot)) return;
  const files = getStaticFiles();
  return paths(slot)
    .map((path) => files.find((file) => file.name === path))
    .find(Boolean);
};
export const slots = ['select', 'play', 'result', 'stream'];

export const useCapture = (slot: string) => {
  const [file, setFile] = useState(() => match(slot));
  useEffect(() => {
    if (!slots.includes(slot) || !getRemotionEnvironment().isStudio) return;
    const listeners = paths(slot).map((path) => watchStaticFile(path, () => setFile(match(slot))));
    return () => listeners.forEach((l) => l.cancel());
  }, [slot]);
  return file;
};

// At 24 fps: show the caption alongside the clip first, then enlarge the full source without cropping.
export const expandAt = 104;
export const expandFrames = 18;
export const Capture = ({ file }: { file: NonNullable<ReturnType<typeof useCapture>> }) => {
  const src = staticFile(file.name);
  const style: React.CSSProperties = {
    width: '100%',
    height: '100%',
    objectFit: 'contain',
    display: 'block',
  };
  return /\.(mp4|webm)$/.test(file.name) ? (
    <OffthreadVideo key={file.lastModified} src={src} muted style={style} />
  ) : (
    <Img key={file.lastModified} src={src} style={style} />
  );
};
