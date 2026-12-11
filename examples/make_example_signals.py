"""Generate placeholder stereo signals for examples/spatial_test_config.json.

These are NOT auralizations: just pink-noise bursts with a simple level/time difference
between the two loudspeakers, so the spatial example can be run end to end. Replace them
with your own auralized files (and update the config) for a real test.

Usage:  python examples/make_example_signals.py
"""
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 48000
OUT = Path(__file__).resolve().parent / "spatial_signals"
POSITIONS = [(az, el) for el in (0, 30) for az in (-90, -30, 0, 30, 90, 150, 180, -150)]


def pink_noise(n, rng):
    white = rng.standard_normal(n)
    spectrum = np.fft.rfft(white)
    f = np.arange(len(spectrum))
    f[0] = 1
    pink = np.fft.irfft(spectrum / np.sqrt(f), n)
    return pink / np.max(np.abs(pink))


def burst_train(rng):
    burst = int(0.25 * SR)
    gap = int(0.15 * SR)
    fade = int(0.01 * SR)
    env = np.ones(burst)
    env[:fade] = np.linspace(0, 1, fade)
    env[-fade:] = np.linspace(1, 0, fade)
    parts = []
    for _ in range(3):
        parts += [pink_noise(burst, rng) * env, np.zeros(gap)]
    return np.concatenate(parts)


def main():
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(1)
    for az, el in POSITIONS:
        sig = burst_train(rng) * 0.3
        # crude stereo cue: positive azimuth = left (SOFA convention)
        pan = np.sin(np.radians(az))           # -1 (right) .. 1 (left)
        left = sig * np.sqrt((1 + pan) / 2)
        right = sig * np.sqrt((1 - pan) / 2)
        if abs(az) > 90:                         # "behind": duller sound
            kernel = np.ones(8) / 8
            left, right = np.convolve(left, kernel, "same"), np.convolve(right, kernel, "same")
        if el > 0:                               # "above": brighter sound
            left, right = left - 0.5 * np.roll(left, 1), right - 0.5 * np.roll(right, 1)
        stereo = np.stack([left, right], axis=1).astype(np.float32)
        name = f"az{az}_el{el}.wav"
        sf.write(OUT / name, stereo, SR, subtype="PCM_24")
        print("written", OUT / name)


if __name__ == "__main__":
    main()
