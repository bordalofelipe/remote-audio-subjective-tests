"""Load, normalize and validate the test configuration.

The format is a superset of web-audio-subjective-tests' subjective_test_config.json:
every field that project understands keeps the same meaning here, and new fields are
optional.
"""
import copy
import json
from pathlib import Path

import soundfile as sf

AUDIO_EXTS = (".wav", ".flac", ".ogg", ".mp3", ".aif", ".aiff", ".w64", ".rf64")
UNSUPPORTED_AUDIO_EXTS = (".aac", ".m4a", ".wma", ".opus")
ROLES = ("references", "testSignals", "anchors")
ROLE_SINGULAR = {"references": "reference", "testSignals": "test", "anchors": "anchor"}

DEFAULT_UI_TEXT = {
    "loading": "Carregando...",
    "start": "Iniciar teste",
    "participantIdLabel": "ID do participante",
    "participantIdRequired": "Informe o ID do participante.",
    "submit": "Avaliar",
    "progress": "Questão {current} de {total}",
    "play": "Tocar",
    "pause": "Pausar",
    "select": "Selecione",
    "mustPlayFirst": "Toque o áudio antes de responder.",
    "maxPlaysReached": "Limite de reproduções atingido.",
    "connectionLost": "Sem conexão com o computador. Tentando novamente...",
    "resumeTitle": "Há um teste em andamento",
    "resumeInfo": "{participant}: {answered} de {total} respondidas",
    "resume": "Continuar de onde parou",
    "startOver": "Começar de novo",
    "back": "Voltar",
    "finishTitle": "Teste concluído",
    "finishMessage": "Obrigado pela participação!",
    "azimuthTitle": "Azimute (vista de cima)",
    "elevationTitle": "Elevação (vista lateral)",
}

DEFAULT_DIRECTION_LABELS = {
    "front": "Frente", "back": "Trás", "left": "Esq.", "right": "Dir.",
    "up": "Cima", "down": "Baixo",
}


class ConfigError(Exception):
    pass


def _is_audio_path(value):
    return isinstance(value, str) and value.lower().endswith(AUDIO_EXTS)


def _as_list(value):
    if value is None or value is False:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _num(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{where}: esperado um número, recebido {value!r}")
    return float(value)


def _normalize_axis(axis, default_range, where, full_circle_ok):
    if axis is None:
        axis = {}
    if not isinstance(axis, dict):
        raise ConfigError(f"{where}: esperado um objeto")
    rng = axis.get("range", default_range)
    if not (isinstance(rng, list) and len(rng) == 2):
        raise ConfigError(f"{where}.range: esperado [min, max]")
    lo, hi = _num(rng[0], f"{where}.range"), _num(rng[1], f"{where}.range")
    if lo >= hi:
        raise ConfigError(f"{where}.range: min deve ser menor que max")
    if not full_circle_ok and (lo < -90 or hi > 90):
        raise ConfigError(f"{where}.range: a elevação deve ficar entre -90 e 90")
    if full_circle_ok and hi - lo > 360:
        raise ConfigError(f"{where}.range: o intervalo de azimute não pode passar de 360°")
    step = _num(axis.get("step", 1), f"{where}.step")
    if step <= 0:
        raise ConfigError(f"{where}.step deve ser maior que zero")

    def angles(key):
        values = axis.get(key)
        if not isinstance(values, list):
            raise ConfigError(f"{where}.{key}: esperada uma lista de ângulos")
        values = [_num(v, f"{where}.{key}") for v in values]
        for v in values:
            if full_circle_ok and hi - lo >= 360:
                continue  # any angle is valid on a full circle
            if not lo <= v <= hi:
                raise ConfigError(f"{where}.{key}: {v:g}° fora do intervalo {rng}")
        return values

    positions = None if axis.get("positions") is None else angles("positions")
    if positions == []:
        raise ConfigError(f"{where}.positions: esperada uma lista de ângulos")
    ticks = [] if axis.get("ticks") is None else angles("ticks")
    return {"range": [lo, hi], "step": step, "positions": positions, "ticks": ticks}


def _normalize_direction_scale(scale, where):
    out = {"type": "direction"}
    azimuth = scale.get("azimuth", {})
    out["azimuth"] = (
        None if azimuth is False or azimuth is None
        else _normalize_axis(azimuth, [-180, 180], f"{where}.azimuth", True)
    )
    elevation = scale.get("elevation", {})
    out["elevation"] = (
        None if elevation is False or elevation is None
        else _normalize_axis(elevation, [-90, 90], f"{where}.elevation", False)
    )
    if out["azimuth"] is None and out["elevation"] is None:
        raise ConfigError(f"{where}: azimuth e elevation não podem estar desligados ao mesmo tempo")
    convention = scale.get("convention", "ccw")
    if convention not in ("ccw", "cw"):
        raise ConfigError(f"{where}.convention: use \"ccw\" (positivo à esquerda) ou \"cw\" (positivo à direita)")
    out["convention"] = convention
    out["showValue"] = scale.get("showValue", False)
    if not isinstance(out["showValue"], bool):
        raise ConfigError(f"{where}.showValue: use true ou false")
    speakers = []
    for i, spk in enumerate(_as_list(scale.get("showLoudspeakers"))):
        if not isinstance(spk, dict):
            raise ConfigError(f"{where}.showLoudspeakers[{i}]: esperado {{\"azimuth\":..,\"elevation\":..}}")
        speakers.append({
            "azimuth": _num(spk.get("azimuth", 0), f"{where}.showLoudspeakers[{i}].azimuth"),
            "elevation": _num(spk.get("elevation", 0), f"{where}.showLoudspeakers[{i}].elevation"),
        })
    out["showLoudspeakers"] = speakers
    pairs = scale.get("pairs")
    if pairs is not None:
        if out["azimuth"] is None:
            raise ConfigError(f"{where}.pairs precisa do azimute; para só elevação, use elevation.positions")
        if not isinstance(pairs, list) or not pairs:
            raise ConfigError(f"{where}.pairs: esperada uma lista de {{azimuth, elevation}}")
        pairs = [{
            "azimuth": _num(p.get("azimuth"), f"{where}.pairs[{i}].azimuth"),
            "elevation": _num(p.get("elevation", 0), f"{where}.pairs[{i}].elevation"),
        } for i, p in enumerate(pairs)]
    out["pairs"] = pairs
    out["labels"] = {**DEFAULT_DIRECTION_LABELS, **(scale.get("labels") or {})}
    return out


def _normalize_scale(scale, where):
    if not isinstance(scale, dict):
        raise ConfigError(f"{where}: escala ausente ou inválida")
    kind = scale.get("type")
    if kind == "direction":
        return _normalize_direction_scale(scale, where)
    if kind not in ("discrete", "dropdown", "continuous"):
        raise ConfigError(f"{where}.type: tipo de escala não suportado: {kind!r}")
    out = copy.deepcopy(scale)
    out.setdefault("labels", [])
    out.setdefault("values", None)
    if kind in ("discrete", "dropdown") and not out["labels"]:
        raise ConfigError(f"{where}.labels: a escala {kind} precisa de rótulos")
    if kind == "continuous":
        rng = out.get("range") or [0, 100]
        out["range"] = [_num(rng[0], f"{where}.range"), _num(rng[1], f"{where}.range")]
        out.setdefault("step", 1)
        out.setdefault("borderLabels", None)
    return out


def _stimulus_prompt(prompts, role, index):
    singular = ROLE_SINGULAR[role]
    if role == "testSignals":
        keys = [str(index)]
    else:
        keys = [f"{singular}{index}"] + ([singular] if index == 0 else [])
    for key in keys:
        if key in prompts:
            return prompts[key]
    return ""


def _normalize_stimulus(entry, role, index, prompts, base_dir, where):
    stim = {
        "role": ROLE_SINGULAR[role],
        "index": index,
        "key": f"{ROLE_SINGULAR[role]}{index}",
        "prompt": _stimulus_prompt(prompts, role, index),
    }
    if not isinstance(entry, str):
        raise ConfigError(f"{where}: cada estímulo deve ser um texto (caminho do áudio), não {entry!r}")
    if entry.lower().endswith(UNSUPPORTED_AUDIO_EXTS):
        raise ConfigError(f"{where}: formato de áudio não suportado: {entry}. Converta o arquivo para WAV ou FLAC.")

    if _is_audio_path(entry):
        file = entry
        path = (base_dir / file).resolve()
        if not path.is_file():
            raise ConfigError(f"{where}: arquivo de áudio não encontrado: {file} (procurado em {path})")
        try:
            info = sf.info(str(path))
        except Exception as exc:  # unsupported format, corrupt file, ...
            raise ConfigError(f"{where}: não foi possível abrir {file}: {exc}") from exc
        stim.update({
            "kind": "audio",
            "file": file,
            "duration": info.duration,
            "samplerate": info.samplerate,
            "channels": info.channels,
            "_path": str(path),
        })
    else:
        stim.update({"kind": "text", "text": entry})
    return stim


def _int_or_none(value, where, minimum=1):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{where}: esperado um inteiro >= {minimum}")
    return value


def load_config(config_path):
    config_path = Path(config_path).resolve()
    if not config_path.is_file():
        raise ConfigError(f"Arquivo de configuração não encontrado: {config_path}")
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{config_path.name}: JSON inválido (linha {exc.lineno}, coluna {exc.colno}): {exc.msg}") from exc
    base_dir = config_path.parent

    audio = {"device": None, "hostApi": None, "channels": 2, "channelMap": None,
             "exclusive": False, "blocksize": 0, "rampMs": 5}
    audio.update(raw.get("audio") or {})
    if audio["channelMap"] is not None:
        cmap = audio["channelMap"]
        if not isinstance(cmap, list) or not cmap or any(
                isinstance(c, bool) or not isinstance(c, int) or c < 1 for c in cmap):
            raise ConfigError("audio.channelMap: esperada uma lista de canais de saída, a partir de 1 (ex.: [1, 2])")
        audio["channels"] = len(cmap)
    audio["channels"] = _int_or_none(audio["channels"], "audio.channels")

    # Same options as the command line (which wins when both are given).
    server = {"port": 8000, "host": "0.0.0.0", "results": None}
    server.update(raw.get("server") or {})
    if isinstance(server["port"], bool) or not isinstance(server["port"], int) or not 1 <= server["port"] <= 65535:
        raise ConfigError("server.port: esperado um inteiro entre 1 e 65535")
    if server["results"] is not None:
        if not isinstance(server["results"], str) or not server["results"].strip():
            raise ConfigError("server.results: esperado o caminho de uma pasta")
        server["results"] = str((base_dir / server["results"]).resolve())

    home = {"title": "", "message": "", "buttonText": None,
            "askParticipantId": True, "participantIdLabel": None}
    home.update(raw.get("homeInfo") or {})
    finish = {"title": None, "message": None}
    finish.update(raw.get("finishInfo") or {})

    rand = {"shuffleQuestions": False, "repetitions": 1, "seed": None}
    rand.update(raw.get("randomization") or {})
    rand["repetitions"] = _int_or_none(rand["repetitions"], "randomization.repetitions")
    if rand["seed"] is not None and (isinstance(rand["seed"], bool) or not isinstance(rand["seed"], int)):
        raise ConfigError("randomization.seed: esperado um inteiro ou null")

    show_progress = raw.get("showProgress", False)
    if not isinstance(show_progress, bool):
        raise ConfigError("showProgress: use true ou false")

    ui_text = {**DEFAULT_UI_TEXT, **(raw.get("uiText") or {})}

    questions_raw = raw.get("questions")
    if not isinstance(questions_raw, list) or not questions_raw:
        raise ConfigError("A config precisa de uma lista \"questions\" não vazia")

    questions = []
    audio_files = {}
    for qi, q in enumerate(questions_raw):
        where = f"questions[{qi}]"
        if not isinstance(q, dict):
            raise ConfigError(f"{where}: esperado um objeto")
        prompts = q.get("prompts") or {}
        stimuli = {}
        for role in ROLES:
            entries = q.get(role)
            if entries is None and role != "testSignals":
                entries = q.get(ROLE_SINGULAR[role])  # "anchor"/"reference" (singular) also accepted
            stimuli[role] = [
                _normalize_stimulus(e, role, i, prompts, base_dir, f"{where}.{role}[{i}]")
                for i, e in enumerate(_as_list(entries))
            ]
        if not stimuli["testSignals"]:
            raise ConfigError(f"{where}.testSignals: a questão precisa de pelo menos um sinal de teste")
        for role in ROLES:
            for stim in stimuli[role]:
                if stim["kind"] == "audio":
                    if stim["channels"] > audio["channels"]:
                        raise ConfigError(
                            f"{where}: {stim['file']} tem {stim['channels']} canais, mas a saída está "
                            f"configurada com {audio['channels']} (audio.channels / audio.channelMap)")
                    audio_files[stim["_path"]] = stim

        questions.append({
            "index": qi,
            "id": q.get("id", qi + 1),
            "name": q.get("name", ""),
            "description": q.get("description", ""),
            "scale": _normalize_scale(q.get("scale"), f"{where}.scale"),
            "stimuli": stimuli,
            "shuffleTestSignals": bool(q.get("shuffleTestSignals", False)),
            "splitTestSignals": bool(q.get("splitTestSignals", False)),
            "referenceEvaluated": bool(q.get("referenceEvaluated", False)),
            "anchorEvaluated": bool(q.get("anchorEvaluated", False)),
            "submitButtonText": q.get("submitButtonText") or ui_text["submit"],
            "mustPlayBeforeAnswer": bool(q.get("mustPlayBeforeAnswer", False)),
            "maxPlays": _int_or_none(q.get("maxPlays"), f"{where}.maxPlays"),
            "repetitions": _int_or_none(q.get("repetitions"), f"{where}.repetitions") or rand["repetitions"],
        })

    return {
        "path": str(config_path),
        "raw": raw,
        "homeInfo": home,
        "finishInfo": finish,
        "showProgress": show_progress,
        "randomization": rand,
        "server": server,
        "audio": audio,
        "uiText": ui_text,
        "questions": questions,
        "audioFiles": audio_files,
    }


def public_config(cfg):
    """The part of the config the tablet needs (no server paths, no device settings)."""
    def strip(stim):
        return {k: v for k, v in stim.items() if not k.startswith("_")}

    questions = []
    for q in cfg["questions"]:
        q2 = dict(q)
        q2["stimuli"] = {role: [strip(s) for s in q["stimuli"][role]] for role in ROLES}
        questions.append(q2)
    return {
        "homeInfo": cfg["homeInfo"],
        "finishInfo": cfg["finishInfo"],
        "showProgress": cfg["showProgress"],
        "uiText": cfg["uiText"],
        "questions": questions,
    }


def find_stimulus(cfg, question_index, role, index):
    """Look up a stimulus by (question, role, index); role is 'reference', 'test' or 'anchor'."""
    plural = {v: k for k, v in ROLE_SINGULAR.items()}.get(role)
    if plural is None:
        return None
    try:
        return cfg["questions"][question_index]["stimuli"][plural][index]
    except (IndexError, KeyError, TypeError):
        return None
