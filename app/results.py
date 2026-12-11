"""Write results to disk after every answered page, so nothing is lost if anything crashes."""
import csv
import json
import math
import os
import re
from datetime import datetime

from .config import find_stimulus

SUMMARY_HEADER = ["QuestionId", "QuestionAnswers", "AnchorAnswers", "ReferenceAnswers",
                  "ParticipantId", "Timestamp", "TrialIndex", "QuestionName", "Repetition",
                  "DisplayOrder"]

TRIALS_HEADER = ["ParticipantId", "Timestamp", "TrialIndex", "QuestionId", "QuestionName",
                 "Repetition", "Role", "StimulusIndex", "DisplayPosition", "File", "Label",
                 "ResponseLabel", "ResponseValue", "RespAzimuth", "RespElevation",
                 "TargetAzimuth", "TargetElevation", "AzimuthError", "ElevationError",
                 "GreatCircleError", "FrontBackConfusion", "Plays", "ElapsedMs"]


# ------------------------------------------------------------------ angles

def wrap180(angle):
    """Wrap to (-180, 180]."""
    a = (angle + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def _unit(az, el):
    az, el = math.radians(az), math.radians(el)
    return (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))


def great_circle(az1, el1, az2, el2):
    a, b = _unit(az1, el1), _unit(az2, el2)
    dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
    return math.degrees(math.acos(dot))


def front_back_confusion(t_az, t_el, r_az, r_el):
    """True when the answer is closer to the target mirrored about the interaural axis
    (front <-> back) than to the target itself. Targets on the lateral plane, where the
    mirror coincides with the target, never count."""
    mirror_az = 180.0 - t_az
    to_target = great_circle(t_az, t_el, r_az, r_el)
    to_mirror = great_circle(mirror_az, t_el, r_az, r_el)
    return to_mirror + 1e-9 < to_target


def angular_errors(target_az, target_el, resp_az, resp_el):
    out = {"AzimuthError": "", "ElevationError": "", "GreatCircleError": "", "FrontBackConfusion": ""}
    if target_az is not None and resp_az is not None:
        out["AzimuthError"] = round(wrap180(resp_az - target_az), 3)
    if target_el is not None and resp_el is not None:
        out["ElevationError"] = round(resp_el - target_el, 3)
    if target_az is not None and resp_az is not None:
        t_el = target_el if target_el is not None else 0.0
        r_el = resp_el if resp_el is not None else (t_el if target_el is not None else 0.0)
        out["GreatCircleError"] = round(great_circle(target_az, t_el, resp_az, r_el), 3)
        out["FrontBackConfusion"] = front_back_confusion(target_az, t_el, resp_az, r_el)
    return out


# ------------------------------------------------------------------ session

def safe_name(text):
    text = re.sub(r"[^\w\-]+", "_", str(text).strip(), flags=re.UNICODE).strip("_")
    return text[:60] or "anon"


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _answer_text(resp):
    """One answer as text for the summary CSV (same spirit as the original project)."""
    if resp.get("azimuth") is not None or resp.get("elevation") is not None:
        if resp.get("elevation") is None:
            return _fmt(resp.get("azimuth"))
        return f"{_fmt(resp.get('azimuth'))}/{_fmt(resp.get('elevation'))}"
    if resp.get("label"):
        return str(resp["label"])
    return _fmt(resp.get("value"))


class ResultsError(Exception):
    pass


class Session:
    def __init__(self, cfg, results_dir, session_id, participant_id, trials, seed, user_agent=""):
        self.cfg = cfg
        self.id = session_id
        self.participant_id = participant_id
        self.trials = trials
        self.seed = seed
        self.user_agent = user_agent
        self.started = datetime.now()
        self.answers = {}        # trialIndex -> record
        self.plays = {}          # (trialIndex, stimulusKey) -> count
        self.finished = None

        results_dir.mkdir(parents=True, exist_ok=True)
        base = f"{safe_name(participant_id)}_{self.started:%Y%m%d-%H%M%S}"
        self.summary_path = results_dir / f"{base}.csv"
        self.trials_path = results_dir / f"{base}_trials.csv"
        self.json_path = results_dir / f"{base}.json"
        for path, header in ((self.summary_path, SUMMARY_HEADER), (self.trials_path, TRIALS_HEADER)):
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f, delimiter=";").writerow(header)
        self._write_json()

    # -------------------------------------------------------------- plays

    def count_play(self, trial_index, key):
        k = (trial_index, key)
        self.plays[k] = self.plays.get(k, 0) + 1
        return self.plays[k]

    def plays_for(self, trial_index):
        return {key: n for (ti, key), n in self.plays.items() if ti == trial_index}

    # ------------------------------------------------------------- answers

    def record(self, trial_index, responses, elapsed_ms):
        if not isinstance(trial_index, int) or not 0 <= trial_index < len(self.trials):
            raise ResultsError("trialIndex inválido")
        if trial_index in self.answers:
            raise ResultsError("Esta questão já foi respondida")
        trial = self.trials[trial_index]
        q = self.cfg["questions"][trial["questionIndex"]]
        now = datetime.now()
        display_pos = {i: p for p, i in enumerate(trial["testSignalOrder"])}

        clean = []
        for r in responses if isinstance(responses, list) else []:
            role, idx = r.get("role"), r.get("index")
            stim = find_stimulus(self.cfg, trial["questionIndex"], role, idx)
            if stim is None or (role == "test" and idx not in display_pos):
                raise ResultsError(f"Resposta para estímulo desconhecido: {role}{idx}")
            clean.append({
                "role": role, "index": idx,
                "label": r.get("label"), "value": r.get("value"),
                "azimuth": r.get("azimuth"), "elevation": r.get("elevation"),
                "stim": stim,
            })

        # the page enforces these too; checking here keeps the data clean whatever the client
        given = {(c["role"], c["index"]) for c in clean}
        if len(given) != len(clean):
            raise ResultsError("Resposta duplicada para o mesmo estímulo")
        required = [("test", i) for i in trial["testSignalOrder"]]
        if q["referenceEvaluated"]:
            required += [("reference", s["index"]) for s in q["stimuli"]["references"]]
        if q["anchorEvaluated"]:
            required += [("anchor", s["index"]) for s in q["stimuli"]["anchors"]]
        missing = [f"{r}{i}" for r, i in required if (r, i) not in given]
        if missing:
            raise ResultsError(f"Faltam respostas: {', '.join(missing)}")
        for c in clean:
            if c["azimuth"] is None and c["value"] is None and not c["label"]:
                raise ResultsError(f"Resposta vazia para {c['role']}{c['index']}")
            if (q["mustPlayBeforeAnswer"] and c["stim"]["kind"] == "audio"
                    and not self.plays.get((trial_index, c["stim"]["key"]))):
                raise ResultsError(f"{c['role']}{c['index']} precisa ser tocado antes de responder")

        # trials CSV: one row per answered stimulus, in display order (refs, tests, anchors)
        role_order = {"reference": 0, "test": 1, "anchor": 2}
        clean.sort(key=lambda c: (role_order[c["role"]], display_pos.get(c["index"], c["index"])
                                  if c["role"] == "test" else c["index"]))
        rows = []
        for c in clean:
            stim = c["stim"]
            t_az, t_el = stim.get("targetAzimuth"), stim.get("targetElevation")
            errs = angular_errors(t_az, t_el, c["azimuth"], c["elevation"])
            rows.append([
                self.participant_id, now.isoformat(timespec="seconds"), trial_index, q["id"], q["name"],
                trial["repetition"], c["role"], c["index"],
                display_pos.get(c["index"], "") if c["role"] == "test" else "",
                stim.get("file") or stim.get("text", ""), stim.get("label", ""),
                c["label"] or "", _fmt(c["value"]), _fmt(c["azimuth"]), _fmt(c["elevation"]),
                _fmt(t_az), _fmt(t_el), errs["AzimuthError"], errs["ElevationError"],
                errs["GreatCircleError"], errs["FrontBackConfusion"],
                self.plays.get((trial_index, stim["key"]), 0), elapsed_ms,
            ])
            c["errors"] = errs

        # summary CSV: the original project's columns plus context
        def joined(role):
            items = sorted((c for c in clean if c["role"] == role), key=lambda c: c["index"])
            return ",".join(_answer_text(c) for c in items) or "null"

        summary = [q["id"], joined("test"), joined("anchor"), joined("reference"),
                   self.participant_id, now.isoformat(timespec="seconds"), trial_index, q["name"],
                   trial["repetition"], ",".join(str(i) for i in trial["testSignalOrder"])]

        with open(self.trials_path, "a", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter=";").writerows(rows)
        with open(self.summary_path, "a", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter=";").writerow(summary)

        self.answers[trial_index] = {
            "trialIndex": trial_index,
            "questionIndex": trial["questionIndex"],
            "questionId": q["id"],
            "repetition": trial["repetition"],
            "testSignalOrder": trial["testSignalOrder"],
            "answeredAt": now.isoformat(timespec="seconds"),
            "elapsedMs": elapsed_ms,
            "plays": self.plays_for(trial_index),
            "responses": [{k: v for k, v in c.items() if k != "stim"}
                          | {"file": c["stim"].get("file"),
                             "targetAzimuth": c["stim"].get("targetAzimuth"),
                             "targetElevation": c["stim"].get("targetElevation")}
                          for c in clean],
        }
        self._write_json()

    def finish(self):
        self.finished = datetime.now()
        self._write_json()

    def _write_json(self):
        data = {
            "participantId": self.participant_id,
            "sessionId": self.id,
            "started": self.started.isoformat(timespec="seconds"),
            "finished": self.finished.isoformat(timespec="seconds") if self.finished else None,
            "configFile": self.cfg["path"],
            "seed": self.seed,
            "userAgent": self.user_agent,
            "trials": self.trials,
            "answers": [self.answers[k] for k in sorted(self.answers)],
            "config": self.cfg["raw"],
        }
        tmp = self.json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.json_path)

    def progress(self):
        return {"answered": sorted(self.answers), "total": len(self.trials)}


