"""Write results to disk after every answered page, so nothing is lost if anything crashes."""
import csv
import json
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
                 "TargetAzimuth", "TargetElevation", "Plays", "ElapsedMs"]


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


def saved_sessions(cfg, results_dir):
    """Yield (json_path, data) for the saved sessions of this same test, newest first.
    Sessions whose questions differ from the current config are another test: skipped."""
    found = []
    for path in results_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["config"]["questions"] != cfg["raw"]["questions"]:
                continue
            found.append((data["started"], path, data))
        except (OSError, ValueError, KeyError, TypeError):
            continue  # unreadable, or not a results file
    found.sort(key=lambda f: f[0], reverse=True)
    for _, path, data in found:
        yield path, data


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

    @classmethod
    def restore(cls, cfg, json_path, data):
        """Rebuild an unfinished session from its JSON file, to continue in the same files."""
        s = cls.__new__(cls)
        s.cfg = cfg
        s.id = data["sessionId"]
        s.participant_id = data["participantId"]
        s.trials = data["trials"]
        s.seed = data["seed"]
        s.user_agent = data.get("userAgent", "")
        s.started = datetime.fromisoformat(data["started"])
        s.finished = None
        s.answers = {a["trialIndex"]: a for a in data["answers"]}
        s.plays = {}
        for a in data["answers"]:
            s.plays.update({(a["trialIndex"], key): n for key, n in a.get("plays", {}).items()})
        # plays on the page that was open (files from older versions don't have them)
        for p in data.get("plays", []):
            s.plays[(p["trialIndex"], p["stimulus"])] = p["count"]
        s.json_path = json_path
        s.summary_path = json_path.with_suffix(".csv")
        s.trials_path = json_path.with_name(json_path.stem + "_trials.csv")
        return s

    # -------------------------------------------------------------- plays

    def count_play(self, trial_index, key):
        k = (trial_index, key)
        self.plays[k] = self.plays.get(k, 0) + 1
        try:
            self._write_json()  # so maxPlays still holds if the program is restarted
        except OSError:
            pass  # file briefly locked (antivirus, sync): the next write includes this play
        return self.plays[k]

    def plays_for(self, trial_index):
        return {key: n for (ti, key), n in self.plays.items() if ti == trial_index}

    # ------------------------------------------------------------- answers

    def _trials_columns(self):
        """Columns of this session's trials CSV, as in the file itself: a resumed session may
        have been started by a version with other columns, and its rows must stay aligned."""
        try:
            with open(self.trials_path, newline="", encoding="utf-8-sig") as f:
                return next(csv.reader(f, delimiter=";"), None) or TRIALS_HEADER
        except FileNotFoundError:
            return TRIALS_HEADER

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
            rows.append({
                "ParticipantId": self.participant_id,
                "Timestamp": now.isoformat(timespec="seconds"),
                "TrialIndex": trial_index,
                "QuestionId": q["id"],
                "QuestionName": q["name"],
                "Repetition": trial["repetition"],
                "Role": c["role"],
                "StimulusIndex": c["index"],
                "DisplayPosition": display_pos.get(c["index"], "") if c["role"] == "test" else "",
                "File": stim.get("file") or stim.get("text", ""),
                "Label": stim.get("label", ""),
                "ResponseLabel": c["label"] or "",
                "ResponseValue": _fmt(c["value"]),
                "RespAzimuth": _fmt(c["azimuth"]),
                "RespElevation": _fmt(c["elevation"]),
                "TargetAzimuth": _fmt(stim.get("targetAzimuth")),
                "TargetElevation": _fmt(stim.get("targetElevation")),
                "Plays": self.plays.get((trial_index, stim["key"]), 0),
                "ElapsedMs": elapsed_ms,
            })

        # summary CSV: the original project's columns plus context
        def joined(role):
            items = sorted((c for c in clean if c["role"] == role), key=lambda c: c["index"])
            return ",".join(_answer_text(c) for c in items) or "null"

        summary = [q["id"], joined("test"), joined("anchor"), joined("reference"),
                   self.participant_id, now.isoformat(timespec="seconds"), trial_index, q["name"],
                   trial["repetition"], ",".join(str(i) for i in trial["testSignalOrder"])]

        with open(self.trials_path, "a", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, self._trials_columns(), delimiter=";", restval="",
                           extrasaction="ignore").writerows(rows)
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
            "plays": [{"trialIndex": ti, "stimulus": key, "count": n}
                      for (ti, key), n in sorted(self.plays.items())],
            "config": self.cfg["raw"],
        }
        tmp = self.json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.json_path)

    def progress(self):
        return {"answered": sorted(self.answers), "total": len(self.trials)}


