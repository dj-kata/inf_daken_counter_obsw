"""Tap / Return. Original instrumental for the 118-second, 120 BPM cut.

Optional rebuild: python -m pip install numpy scipy; python tools/score.py
Requires ffmpeg on PATH. No external audio, samples or MIDI files.
"""
from pathlib import Path
import subprocess

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parents[1]
SR = 44100
SECONDS = 118
TAU = np.pi * 2
rng = np.random.default_rng(471)
out = np.zeros((SR * SECONDS, 2), dtype=np.float64)


def time(duration):
    return np.arange(round(SR * duration)) / SR


def note(n):
    return 440 * 2 ** ((n - 69) / 12)


def put(start, samples, amp=1, pan=0):
    i = round(start * SR)
    end = min(len(out), i + len(samples))
    if end <= i:
        return
    left, right = np.sqrt([1 - pan, 1 + pan])
    out[i:end] += amp * samples[:end - i, None] * np.array([left, right])


def osc(n, t, detune=1):
    return np.sin(TAU * note(n) * t * detune)


def env(t, attack, tail):
    return np.minimum(t / attack, 1) * np.minimum((t[-1] - t) / tail, 1)


def noise(t, lower, upper):
    b = butter(2, [lower, upper], btype='bandpass', fs=SR, output='sos')
    return sosfilt(b, rng.standard_normal(len(t)))


def kick(s, v=1):
    t = time(.35)
    body = np.sin(TAU * (51 * t + 2.4 * (1 - np.exp(-43 * t))))
    put(s, (.93 * body * np.exp(-13 * t) + .24 * noise(t, 1400, 7000)
            * np.exp(-190 * t)) * env(t, .001, .035), v)


def snap(s, v):
    t = time(.24)
    body = .31 * np.sin(TAU * (193 * t + .36 * (1 - np.exp(-89 * t)))) * np.exp(-29 * t)
    clap = np.exp(-26 * t) + .6 * np.exp(-75 * abs(t - .009)) + .35 * np.exp(-54 * abs(t - .019))
    put(s, (body + .34 * noise(t, 800, 9700) * clap) * env(t, .001, .02), v, .03)


def hat(s, v, long=False):
    t = time(.26 if long else .11)
    put(s, noise(t, 6300, 15700) * env(t, .001, .03) * np.exp((-20 if long else -68) * t),
        v, rng.uniform(-.47, .47))


def bass(s, n, d, v):
    t = time(d)
    x = sum(a * osc(n + i, t) for i, a in [(0, 1), (12, .28), (19, .13), (24, .08)])
    put(s, x * env(t, .014, .06) * np.exp(-1.6 * t), v)


def pluck(s, n, v, pan, long=False):
    t = time(1.55 if long else .75)
    x = TAU * t * note(n)
    y = (np.sin(x + .58 * np.exp(-11 * t) * np.sin(2 * x)) +
         .23 * np.sin(1.004 * x) + .16 * np.sin(3.002 * x) * np.exp(-7 * t))
    y *= env(t, .004, .15) * np.exp((-3.6 if long else -7.5) * t)
    for lag, scale, side in [(0, 1, pan), (.375, .22, -pan), (.75, .075, pan)]:
        put(s + lag, y, v * scale, side)


# Dmaj9, F#m9, Aadd9, C#m7; answer ends on E6.
chords = [(38, (54, 57, 61, 64)), (42, (52, 57, 61, 68)),
          (33, (52, 57, 59, 61)), (37, (52, 56, 59, 64)),
          (38, (54, 57, 61, 64)), (42, (52, 57, 61, 68)),
          (35, (54, 57, 61, 62)), (40, (52, 56, 59, 61))]
hooks = [
    [(0, 76), (3, 73), (6, 69), (11, 71), (14, 73)],
    [(2, 68), (5, 69), (8, 73), (12, 76)],
    [(0, 73), (6, 71), (8, 69), (11, 64)],
    [(2, 68), (6, 71), (9, 68), (12, 64)],
    [(0, 66), (3, 69), (7, 73), (11, 76)],
    [(0, 80), (3, 76), (6, 73), (12, 69)],
    [(2, 71), (6, 69), (9, 66), (12, 62)],
    [(1, 64), (6, 68), (10, 71), (14, 73)],
]
for bar in range(59):
    s = bar * 2
    phase = (bar - 3) % 8
    section = (bar - 3) // 4
    offset = (bar - 3) % 4
    root, tones = chords[phase]
    if bar == 58:
        root, tones = 33, (52, 57, 61, 69)
    quiet = section in [-1, 1, 3, 7, 10, 13]
    fill = offset == 3
    # Sidechained pad: different phase and gentle detuning across the stereo image.
    t = time(2.33)
    volume = env(t, .11, .44) * (.96 - .52 * np.exp(-11 * (t % .5)))
    for j, n in enumerate(tones):
        p = -.62 + .413 * j
        put(s, (osc(n, t, .997) + .57 * osc(n + 12, t, 1.0015)) * volume, .067, p)
        put(s, (osc(n, t, 1.0025) + .25 * osc(n + 19, t)) * volume, .058, -p)
    if bar == 58:
        bass(s, root, 1.43, .35)
        for j, n in enumerate((61, 64, 69, 76)):
            pluck(s + .064 * j, n, .17, .25 - .15 * j, True)
        break
    # Each scene changes after four complete bars.
    if offset == 0:
        t = time(.6)
        put(s - .58, noise(t, 1800, 7200) * env(t, .58, .036) ** 3, .13)
        pluck(s, tones[-1] + 12, .078, -.45, True)
    if bar < 3 or section in [0, 4, 5, 8, 9, 11, 12, 13]:
        for i, n in hooks[phase]:
            pluck(s + i / 8, n, .147 if quiet else .18, .11 * np.sin(i), True)
    for j, i in enumerate([0, 3, 6, 9, 12, 14] if not quiet else [0, 6, 12]):
        pluck(s + i / 8, tones[(j + bar // 4) % 4], .104, -.49 if j % 2 else .47)
    if bar == 0:
        continue
    bass(s + .036, root, .52, .42)
    if not quiet:
        bass(s + .62, root + 12, .21, .25)
        bass(s + .88, root, .47, .39)
        bass(s + 1.44, root + (7 if offset in [1, 3] else 12), .27, .26)
    else:
        bass(s + 1.05, root, .68, .32)
    if bar in [2, 14, 34, 46, 57]:
        for i in [0, 3, 6, 9]:
            snap(s + i / 8, .6 - i * .028)
        continue
    for i in ([0, 7, 10] if quiet else ([0, 4, 7, 10] if fill else [0, 4, 8, 12])):
        kick(s + i / 8, .66 if quiet else .78)
    for i in [4, 12]:
        snap(s + i / 8 + .007, .55 if quiet else .82)
    for i in range(0, 16, 2):
        hat(s + i / 8, .042 if i % 4 == 0 else .105, i == 14 and not quiet)
    if not quiet:
        for i in ([3, 7, 11, 13, 15] if fill else [5, 11]):
            hat(s + i / 8 + .009, .053)

out *= np.minimum(1, np.arange(len(out))[::-1] / (1.21 * SR))[:, None]
out = np.tanh(out * 1.02) * .84
wavfile.write(ROOT / 'score.wav', SR, (out * 32767).astype(np.int16))
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(ROOT / 'score.wav'),
                '-codec:a', 'libmp3lame', '-b:a', '144k', '-ar', '44100',
                '-metadata', 'title=Tap / Return', str(ROOT / 'public' / 'score.mp3')], check=True)
