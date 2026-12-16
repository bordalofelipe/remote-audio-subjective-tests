"""Remote Audio Subjective Tests.

Starts a web server on this computer. The test page can be opened on any device on the same
network (e.g. a tablet) or on this computer itself; the page only controls the test, and the
audio plays on this computer's sound card.

Meant to be double-clicked: the config is the .json file next to the program, and run options
come from its "server" and "audio" sections (the command line, if used, overrides them).
"""
import argparse
import json
import os
import socket
import sys
from pathlib import Path

from app import paths
from app.config import ConfigError, load_config


def lan_addresses():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # the address of the interface used for the default route (no packet is sent)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


def setup_console(title):
    """Windows console: set the title and turn off "Quick Edit", in which a click inside the
    window pauses the program until a key is pressed (the test would freeze)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetConsoleTitleW(title)
        handle = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.c_uint32()
        if k32.GetConsoleMode(handle, ctypes.byref(mode)):
            ENABLE_QUICK_EDIT_MODE, ENABLE_EXTENDED_FLAGS = 0x0040, 0x0080
            k32.SetConsoleMode(handle, (mode.value & ~ENABLE_QUICK_EDIT_MODE) | ENABLE_EXTENDED_FLAGS)
    except Exception:
        pass


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="RemoteAudioTest",
        description="Testes subjetivos de áudio: o computador toca, um navegador (tablet ou local) controla. "
                    "Sem opções, usa a config .json da pasta do programa e as seções \"server\" e \"audio\" dela.")
    p.add_argument("--config", help="arquivo de configuração (padrão: o .json da pasta do programa)")
    p.add_argument("--port", type=int, help="porta HTTP (config: server.port; padrão 8000)")
    p.add_argument("--host", help="endereço de escuta (config: server.host; padrão todas as interfaces)")
    p.add_argument("--device", help="dispositivo de saída: índice ou parte do nome (config: audio.device)")
    p.add_argument("--host-api", help="API de áudio: MME, DirectSound, WASAPI, WDM-KS, ASIO (config: audio.hostApi)")
    p.add_argument("--results", help="pasta dos resultados (config: server.results; padrão results/ ao lado do programa)")
    p.add_argument("--list-devices", action="store_true", help="lista os dispositivos de saída e sai")
    return p.parse_args(argv)


def find_config():
    """The test config is the .json file (with a "questions" list) in the program's folder."""
    found = []
    for f in sorted(paths.BASE_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("questions"), list):
            found.append(f)
    if len(found) == 1:
        return found[0]
    if not found:
        raise ConfigError(f"Nenhuma configuração (.json com \"questions\") encontrada em {paths.BASE_DIR}")
    raise ConfigError(f"Há mais de uma configuração em {paths.BASE_DIR}: "
                      f"{', '.join(f.name for f in found)}.\n  Deixe só a do teste atual na pasta (ou use --config).")


def enable_asio(host_api):
    """Load the audio library with ASIO. Only on request, because it changes the device numbers.
    Has no effect after app.audio_engine is imported."""
    if "asio" in str(host_api or "").lower():
        os.environ["SD_ENABLE_ASIO"] = "1"


def run(argv):
    args = parse_args(argv)
    setup_console("Remote Audio Test")

    if args.list_devices:
        enable_asio(args.host_api)
        from app.audio_engine import list_devices
        print("Dispositivos de saída:")
        print(list_devices())
        return 0

    try:
        cfg = load_config(args.config or find_config())
    except ConfigError as exc:
        print(f"\nErro na configuração:\n  {exc}\n")
        return 1

    # command line > config > defaults
    srv = cfg["server"]
    port = args.port if args.port is not None else srv["port"]
    host = args.host if args.host is not None else srv["host"]
    results = args.results or srv["results"]
    audio = cfg["audio"]
    host_api = args.host_api if args.host_api is not None else audio["hostApi"]

    # Imported here so --help works even when the audio libraries are broken.
    enable_asio(host_api)
    from app.audio_engine import AudioEngine, AudioError, list_devices
    from app.http_api import AppState, make_server
    from app.trials import build_trials

    try:
        engine = AudioEngine(
            device=args.device if args.device is not None else audio["device"],
            host_api=host_api,
            channels=audio["channels"], channel_map=audio["channelMap"],
            exclusive=audio["exclusive"], blocksize=audio["blocksize"], ramp_ms=audio["rampMs"])
    except (AudioError, ValueError) as exc:
        print(f"\nErro no dispositivo de áudio:\n  {exc}\n\nDispositivos de saída:\n{list_devices()}\n")
        return 1

    files = cfg["audioFiles"]
    print(f"Carregando {len(files)} arquivo(s) de áudio...")
    engine.preload(files.keys())
    for sr, reason in engine.check_samplerates(s["samplerate"] for s in files.values()):
        print(f"  AVISO: o dispositivo pode não aceitar {sr} Hz ({reason}).\n"
              f"         Experimente outra API (--host-api / audio.hostApi) ou converta os arquivos.")

    n_trials = len(build_trials(cfg, seed=1)[0])
    state = AppState(cfg, engine, Path(results).resolve() if results else None)
    try:
        server = make_server(state, host, port)
    except OSError as exc:
        print(f"\nNão foi possível usar a porta {port}: {exc}\n"
              f"O programa já está aberto em outra janela? Senão, escolha outra porta (--port ou server.port).\n")
        engine.close()
        return 1

    lan = lan_addresses()
    setup_console(f"Remote Audio Test — http://{lan[0]}:{port}" if lan else f"Remote Audio Test — http://localhost:{port}")

    print()
    print(f" Versão:      {state.run['version']}")
    print(f" Teste:       {Path(cfg['path']).name}  ({n_trials} página(s) por sessão)")
    print(f" Áudio:       {engine.device_name} ({engine.device_hostapi}), "
          f"saídas {', '.join(str(i + 1) for i in engine.out_index)}")
    print(f" Resultados:  {state.results_dir}")
    print()
    print(" Abra o teste no navegador:")
    print()
    print(f"   Local:  http://localhost:{port}")
    for ip in lan:
        print(f"   Rede:   http://{ip}:{port}")
    print()
    print(" O áudio sai sempre por este computador. Ctrl+C ou fechar a janela encerra.")
    print()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando...")
    finally:
        server.server_close()
        engine.close()
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        try:  # show log lines immediately, even when the output is redirected
            stream.reconfigure(line_buffering=True, errors="replace")
        except (AttributeError, ValueError):
            pass
    try:
        code = run(sys.argv[1:])
    except Exception:
        import traceback
        traceback.print_exc()
        code = 1
    if code and paths.FROZEN:
        # Double-clicked .exe: keep the window open so the error can be read.
        try:
            input("Pressione Enter para fechar...")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(code)


if __name__ == "__main__":
    main()
