"""Plays audio on this computer's sound card, controlled from the HTTP API.

The output stream is opened at each file's own sample rate, so samples reach the driver
untouched (no resampling here). Playback from the beginning of a file is bit-exact up to
the end of the file: no ramp is applied to the stimulus as designed. A short ramp (rampMs)
is applied only when playback is *interrupted or entered midway* (pause, stop, switching to
another stimulus, seek, resume after pause), where the cut would otherwise click. The stream stays open (outputting silence) between
plays and is only reopened when the sample rate changes.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import sounddevice as sd
import soundfile as sf


ASIO_RETRY_SECONDS = 1.5
PA_UNANTICIPATED_HOST_ERROR = -9999  # PortAudio: the error came from the driver


class AudioError(Exception):
    pass


def is_asio(host_api):
    return "asio" in str(host_api or "").lower()


def _init_com():
    """ASIO and WASAPI are COM interfaces: the thread that opens the stream has to initialize COM."""
    import ctypes
    ctypes.windll.ole32.CoInitialize(None)


def list_devices():
    lines = []
    hostapis = sd.query_hostapis()
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_output_channels"] > 0:
            api = hostapis[dev["hostapi"]]["name"]
            default = " (padrão)" if i == sd.default.device[1] else ""
            lines.append(f"  [{i:2d}] {dev['name']}  —  {api}, {dev['max_output_channels']} canais, "
                         f"{dev['default_samplerate']:.0f} Hz{default}")
    return "\n".join(lines)


def resolve_device(spec, host_api=None):
    """Turn a device index or (partial) name and/or a host API name into a device index.

    With only the host API, it is that API's default output; with neither, None (the system default).
    """
    hostapis = sd.query_hostapis()
    devices = sd.query_devices()
    apis = [i for i, a in enumerate(hostapis) if not host_api or str(host_api).lower() in a["name"].lower()]
    if not apis:
        raise AudioError(f"A API de áudio \"{host_api}\" não existe neste computador. "
                         f"Disponíveis: {', '.join(a['name'] for a in hostapis)}.")
    if spec is None or spec == "":
        if not host_api:
            return None
        for i in apis:
            if hostapis[i]["default_output_device"] >= 0:
                return hostapis[i]["default_output_device"]
        raise AudioError(f"A API de áudio \"{host_api}\" não tem nenhuma saída neste computador."
                         + (" O driver ASIO da placa está instalado?" if is_asio(host_api) else ""))
    if isinstance(spec, int) or (isinstance(spec, str) and spec.strip().isdigit()):
        idx = int(spec)
        if not 0 <= idx < len(devices):
            raise AudioError(f"O dispositivo {idx} não existe")
        dev = devices[idx]
        if dev["max_output_channels"] < 1:
            raise AudioError(f"O dispositivo {idx} ({dev['name']}) não tem saídas")
        if dev["hostapi"] not in apis:
            raise AudioError(f"O dispositivo {idx} ({dev['name']}) é da API {hostapis[dev['hostapi']]['name']}, "
                             f"e não \"{host_api}\"")
        return idx
    matches = [i for i, dev in enumerate(devices)
               if dev["max_output_channels"] > 0 and dev["hostapi"] in apis and spec.lower() in dev["name"].lower()]
    if not matches:
        raise AudioError(f"Nenhum dispositivo de saída contém \"{spec}\""
                         + (f" na API \"{host_api}\"" if host_api else "")
                         + ". Use --list-devices para ver os disponíveis.")
    return matches[0]


class AudioEngine:
    def __init__(self, device=None, host_api=None, channels=2, channel_map=None,
                 exclusive=False, blocksize=0, ramp_ms=5):
        self.device = resolve_device(device, host_api)
        dev_info = sd.query_devices(self.device, "output")
        self.device_name = dev_info["name"]
        self.device_hostapi = sd.query_hostapis(dev_info["hostapi"])["name"]
        self.n_logical = channels
        # 0-based indices of the physical outputs that receive logical channels 1..n
        self.out_index = [c - 1 for c in channel_map] if channel_map else list(range(channels))
        self.n_stream = max(self.out_index) + 1
        if self.n_stream > dev_info["max_output_channels"]:
            raise AudioError(f"{self.device_name} tem {dev_info['max_output_channels']} saídas; "
                             f"a config pede {self.n_stream}")
        self.exclusive = exclusive
        self.blocksize = blocksize
        self.ramp_ms = ramp_ms

        self._lock = threading.RLock()
        self._halted = threading.Event()
        self._cache = {}
        self._stream = None
        self._stream_sr = None
        # ASIO and WASAPI fail on threads without COM, and each HTTP request runs on its own:
        # one thread, alive until close(), opens and closes the stream for all of them.
        needs_com = is_asio(self.device_hostapi) or "WASAPI" in self.device_hostapi
        self._com_thread = ThreadPoolExecutor(1, "audio", _init_com) if needs_com else None

        self._buf = None          # (frames, n_logical) float32
        self._sr = None
        self._key = None          # opaque id of the active stimulus
        self._pos = 0
        self._playing = False
        self._gain = 0.0
        self._target = 0.0
        self._ramp_len = 1
        self._saved = {}          # key -> position (seconds) where it was paused

    def describe(self):
        return {"device": self.device_name, "hostApi": self.device_hostapi,
                "outputs": [i + 1 for i in self.out_index], "exclusive": bool(self.exclusive)}

    # ---------------------------------------------------------------- loading

    def _load(self, path):
        if path not in self._cache:
            data, sr = sf.read(path, dtype="float32", always_2d=True)
            n = data.shape[1]
            if n == 1 and self.n_logical > 1:
                data = np.repeat(data, self.n_logical, axis=1)
            elif n < self.n_logical:
                data = np.hstack([data, np.zeros((len(data), self.n_logical - n), np.float32)])
            elif n > self.n_logical:
                raise AudioError(f"{path} tem {n} canais; a saída tem {self.n_logical}")
            self._cache[path] = (np.ascontiguousarray(data), sr)
        return self._cache[path]

    def preload(self, paths):
        for p in paths:
            self._load(p)

    def check_samplerates(self, samplerates):
        """Return a list of sample rates the device refuses (with the reason)."""
        return self._on_stream_thread(self._check_samplerates, samplerates)

    def _check_samplerates(self, samplerates):
        problems = []
        for sr in sorted(set(samplerates)):
            try:
                sd.check_output_settings(device=self.device, channels=self.n_stream, dtype="float32",
                                         samplerate=sr, extra_settings=self._extra_settings())
            except Exception as exc:
                problems.append((sr, str(exc)))
        return problems

    # ----------------------------------------------------------------- stream

    def _on_stream_thread(self, fn, *args):
        return self._com_thread.submit(fn, *args).result() if self._com_thread else fn(*args)

    def _extra_settings(self):
        if "WASAPI" in self.device_hostapi:
            return sd.WasapiSettings(exclusive=bool(self.exclusive))
        return None

    def _open_stream(self, sr):
        stream = sd.OutputStream(
            samplerate=sr, channels=self.n_stream, dtype="float32", device=self.device,
            blocksize=self.blocksize, callback=self._callback,
            extra_settings=self._extra_settings())
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        return stream

    def _open_asio_stream(self, sr):
        """Some ASIO drivers refuse to open for a moment after being closed: insist a little."""
        deadline = time.monotonic() + ASIO_RETRY_SECONDS
        while True:
            try:
                return self._open_stream(sr)
            except sd.PortAudioError as exc:
                driver_error = len(exc.args) > 1 and exc.args[1] == PA_UNANTICIPATED_HOST_ERROR
                if not driver_error or time.monotonic() > deadline:
                    raise
            time.sleep(0.1)

    def _ensure_stream(self, sr):
        self._on_stream_thread(self._ensure_stream_here, sr)

    def _ensure_stream_here(self, sr):
        if self._stream is not None and self._stream_sr == sr:
            return
        self._close_stream()
        try:
            stream = self._open_asio_stream(sr) if is_asio(self.device_hostapi) else self._open_stream(sr)
        except Exception as exc:
            raise AudioError(f"Não foi possível abrir {self.device_name} ({self.device_hostapi}) "
                             f"a {sr} Hz: {exc}") from exc
        self._stream, self._stream_sr = stream, sr

    def _close_stream(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream, self._stream_sr = None, None

    def close(self):
        self._halt()
        self._on_stream_thread(self._close_stream)
        if self._com_thread:
            self._com_thread.shutdown()

    def _callback(self, outdata, frames, time_info, status):
        outdata.fill(0)
        with self._lock:
            if not self._playing or self._buf is None:
                return
            buf, pos = self._buf, self._pos
            n = min(frames, len(buf) - pos)
            block = buf[pos:pos + n]
            if self._gain != self._target or self._target < 1.0:
                step = (1.0 if self._target > self._gain else -1.0) / self._ramp_len
                g = np.clip(self._gain + step * np.arange(1, n + 1, dtype=np.float32), 0.0, 1.0)
                if self._target >= 1.0:
                    g = np.minimum(g, 1.0)
                block = block * g[:, None]
                self._gain = float(g[-1]) if n else self._gain
            outdata[:n, self.out_index] = block
            self._pos = pos + n
            if self._target == 0.0 and self._gain <= 0.0:
                self._playing = False
                self._halted.set()
            elif self._pos >= len(buf):
                # reached the end: next play of this stimulus starts from the beginning
                self._playing = False
                self._pos = 0
                self._saved.pop(self._key, None)
                self._halted.set()

    # -------------------------------------------------------------- controls

    def _halt(self):
        """Fade out whatever is playing and wait until it is silent."""
        with self._lock:
            if not self._playing:
                return
            self._halted.clear()
            self._target = 0.0
        if not self._halted.wait(0.5):
            with self._lock:  # stream stalled: stop without waiting for the ramp
                self._playing = False

    def play(self, key, path, position=None):
        """Play stimulus `key` (stored in `path`). Without `position` it resumes where that
        stimulus was paused. Returns True when playback starts from the beginning."""
        buf, sr = self._load(path)
        self._halt()
        with self._lock:
            if self._key is not None and self._key != key and self._buf is not None:
                self._saved[self._key] = self._pos / self._sr
        self._ensure_stream(sr)
        with self._lock:
            if position is None:
                pos = int(self._saved.get(key, 0.0) * sr)
            else:
                pos = int(max(0.0, float(position)) * sr)
            if pos < int(0.05 * sr):
                pos = 0  # "from the beginning" is exactly sample 0
            if pos >= len(buf):
                pos = 0
            self._buf, self._sr, self._key, self._pos = buf, sr, key, pos
            self._ramp_len = max(1, int(sr * self.ramp_ms / 1000))
            # from the beginning: the file as designed, no fade-in; midway: fade in
            self._gain = 1.0 if pos == 0 else 0.0
            self._target = 1.0
            self._playing = True
            return pos < int(0.05 * sr)

    def pause(self):
        self._halt()
        with self._lock:
            if self._key is not None and self._buf is not None:
                self._saved[self._key] = self._pos / self._sr

    def stop(self):
        self._halt()
        with self._lock:
            if self._key is not None:
                self._saved.pop(self._key, None)
            self._pos = 0

    def reset(self):
        """Stop and forget all positions (new trial page)."""
        self._halt()
        with self._lock:
            self._saved.clear()
            self._key, self._buf, self._pos = None, None, 0

    def seek(self, position):
        with self._lock:
            if self._buf is None:
                return
            was_playing = self._playing
        if was_playing:
            self._halt()
        with self._lock:
            pos = int(min(max(0.0, float(position)) * self._sr, len(self._buf) - 1))
            self._pos = pos
            self._saved[self._key] = pos / self._sr
            if was_playing:
                self._gain, self._target = 0.0, 1.0
                self._playing = True

    def status(self):
        with self._lock:
            if self._buf is None:
                return {"state": "stopped", "key": None, "position": 0.0, "duration": 0.0}
            playing = self._playing and self._target > 0
            if playing:
                state = "playing"
            elif self._key in self._saved:
                state = "paused"
            else:
                state = "stopped"
            return {
                "state": state,
                "key": self._key,
                "position": self._pos / self._sr,
                "duration": len(self._buf) / self._sr,
                "positions": dict(self._saved),
            }
