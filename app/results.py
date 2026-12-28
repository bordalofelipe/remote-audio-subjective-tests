"""Write results to disk after every answered page, so nothing is lost if anything crashes.

Each session has two files. The JSON is the complete record and the one the session is
resumed from; its "questions" list mirrors the config's, with the pages each question
produced. The CSV (one row per answered stimulus) is derived from it.
"""
import csv
import io
import json
import os
import re
from datetime import datetime

from .config import find_stimulus

CSV_HEADER = ["participant", "page", "question", "repetition", "position", "file",
              "score", "label", "azimuth", "elevation"]


class ResultsError(Exception):
    pass


def safe_name(text):
    text = re.sub(r"[^\w\-]+", "_", str(text).strip(), flags=re.UNICODE).strip("_")
    return text[:60] or "anon"


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _one_line(label):
    """A label's \\n only places the line break on screen: results get a space instead."""
    return re.sub(r"\s*\n\s*", " ", label).strip() if isinstance(label, str) else label


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _write(path, text, encoding="utf-8"):
    """Replace the file in one step, so a crash never leaves it half written."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding=encoding, newline="")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def csv_rows(data):
    """CSV rows of a session, from its JSON data: rated stimuli of the answered pages, in
    the order the participant saw them."""
    pages = [(q, p) for q in data["questions"] for p in q["pages"] if p["answeredAt"]]
    pages.sort(key=lambda qp: qp[1]["page"])
    rows = []
    for q, page in pages:
        position = 0
        for stim in page["stimuli"]:
            if stim["role"] == "test":
                position += 1
            answer = stim["answer"]
            if answer is None:
                continue  # only there to be heard, e.g. a reference that is not rated
            rows.append([
                data["participant"], page["page"], q["id"], page["repetition"],
                position if stim["role"] == "test" else "",
                stim["file"] if "file" in stim else stim["text"],
                *(_fmt(answer.get(k)) for k in ("score", "label", "azimuth", "elevation")),
            ])
    return rows


def saved_sessions(cfg, results_dir):
    """Yield (json_path, data) for the saved sessions of this same test, newest first.
    Sessions whose questions differ from the current config are another test: skipped."""
    found = []
    for path in results_dir.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if "runs" not in data or data["config"]["questions"] != cfg["raw"]["questions"]:
                continue
            found.append((data["started"], path, data))
        except (OSError, ValueError, KeyError, TypeError):
            continue  # unreadable, or not a results file
    found.sort(key=lambda f: f[0], reverse=True)
    for _, path, data in found:
        yield path, data


def _new_page(question, trial):
    """Blank page record, with its stimuli in the order they are shown."""
    stimuli = question["stimuli"]
    shown = [*stimuli["references"], *(stimuli["testSignals"][i] for i in trial["testSignalOrder"]),
             *stimuli["anchors"]]
    return {
        "page": trial["trialIndex"] + 1,
        "repetition": trial["repetition"],
        "answeredAt": None,
        "seconds": None,
        "stimuli": [{"role": s["role"], "index": s["index"],
                     **({"file": s["file"]} if s["kind"] == "audio" else {"text": s["text"]}),
                     "plays": 0, "answer": None} for s in shown],
    }


class Session:
    """One participant's run. `data` is exactly what the JSON file holds."""

    def __init__(self, cfg, json_path, data):
        self.cfg = cfg
        self.data = data
        self.json_path = json_path
        self.csv_path = json_path.with_suffix(".csv")
        self.in_run = False  # whether "runs" already covers this execution of the program
        # trialIndex (page number - 1) -> (question index, page record)
        self._pages = {p["page"] - 1: (qi, p) for qi, q in enumerate(data["questions"]) for p in q["pages"]}

    @classmethod
    def create(cls, cfg, results_dir, session_id, participant, trials, seed, run):
        started = datetime.now()
        stamp = started.isoformat(timespec="seconds")
        results_dir.mkdir(parents=True, exist_ok=True)
        s = cls(cfg, results_dir / f"{safe_name(participant)}_{started:%Y%m%d-%H%M%S}.json", {
            "participant": participant,
            "started": stamp,
            "finished": None,
            "runs": [{"since": stamp, **run}],
            "questions": [{
                "id": q["id"],
                "name": q["name"],
                "pages": [_new_page(q, t) for t in trials if t["questionIndex"] == q["index"]],
            } for q in cfg["questions"]],
            "seed": seed,
            "sessionId": session_id,
            "configFile": cfg["path"],
            "config": cfg["raw"],
        })
        s.in_run = True
        s._write_json()
        s._write_csv()
        return s

    @classmethod
    def restore(cls, cfg, json_path, data):
        """Continue an unfinished session in the same files."""
        return cls(cfg, json_path, data)

    def add_run(self, run):
        """Record that the session was resumed."""
        self.data["runs"].append({"since": _now(), **run})
        self.in_run = True
        try:
            self._write_json()
        except OSError:
            pass  # file briefly locked (antivirus, sync): the next write includes it

    @property
    def id(self):
        return self.data["sessionId"]

    @property
    def participant(self):
        return self.data["participant"]

    @property
    def started(self):
        return self.data["started"]

    @property
    def finished(self):
        return self.data["finished"] is not None

    @property
    def trials(self):
        """The pages as the tablet needs them, in order (same format as build_trials)."""
        return [{
            "questionIndex": qi,
            "questionId": self.data["questions"][qi]["id"],
            "repetition": page["repetition"],
            "testSignalOrder": [s["index"] for s in page["stimuli"] if s["role"] == "test"],
            "trialIndex": ti,
        } for ti, (qi, page) in sorted(self._pages.items())]

    def progress(self):
        return {"answered": [ti for ti, (_, p) in sorted(self._pages.items()) if p["answeredAt"]],
                "total": len(self._pages)}

    # -------------------------------------------------------------- plays

    def count_play(self, trial_index, key):
        for stim in self._pages[trial_index][1]["stimuli"]:
            if f"{stim['role']}{stim['index']}" == key:
                stim["plays"] += 1
        try:
            self._write_json()  # so maxPlays still holds if the program is restarted
        except OSError:
            pass  # file briefly locked (antivirus, sync): the next write includes this play

    def plays_for(self, trial_index):
        if trial_index not in self._pages:
            return {}
        return {f"{s['role']}{s['index']}": s["plays"]
                for s in self._pages[trial_index][1]["stimuli"] if s["plays"]}

    # ------------------------------------------------------------- answers

    def record(self, trial_index, responses, elapsed_ms):
        if not isinstance(trial_index, int) or trial_index not in self._pages:
            raise ResultsError("trialIndex inválido")
        question_index, page = self._pages[trial_index]
        if page["answeredAt"]:
            raise ResultsError("Esta questão já foi respondida")
        q = self.cfg["questions"][question_index]
        shown = {(s["role"], s["index"]): s for s in page["stimuli"]}

        # the page enforces these too; checking here keeps the data clean whatever the client
        answers = {}
        for r in responses if isinstance(responses, list) else []:
            key = (r.get("role"), r.get("index"))
            name = f"{key[0]}{key[1]}"
            if key not in shown:
                raise ResultsError(f"Resposta para estímulo desconhecido: {name}")
            if key in answers:
                raise ResultsError("Resposta duplicada para o mesmo estímulo")
            fields = {"score": r.get("value"), "label": _one_line(r.get("label")) or None,
                      "azimuth": r.get("azimuth"), "elevation": r.get("elevation")}
            scale = q["scale"]
            if scale["type"] == "direction":
                empty = any(scale[axis] and fields[axis] is None for axis in ("azimuth", "elevation"))
            else:
                empty = fields["score"] is None and fields["label"] is None
            if empty:
                raise ResultsError(f"Resposta vazia para {name}")
            if (q["mustPlayBeforeAnswer"] and not shown[key]["plays"]
                    and find_stimulus(self.cfg, question_index, *key)["kind"] == "audio"):
                raise ResultsError(f"{name} precisa ser tocado antes de responder")
            answers[key] = {k: v for k, v in fields.items() if v is not None}

        rated = {"test": True, "reference": q["referenceEvaluated"], "anchor": q["anchorEvaluated"]}
        missing = [f"{role}{i}" for role, i in shown if rated[role] and (role, i) not in answers]
        if missing:
            raise ResultsError(f"Faltam respostas: {', '.join(missing)}")

        for key, answer in answers.items():
            shown[key]["answer"] = answer
        page["answeredAt"] = _now()
        page["seconds"] = None if elapsed_ms is None else round(elapsed_ms / 1000, 1)
        try:
            self._write_json()
        except OSError as exc:  # not saved: leave the page unanswered so it can be sent again
            for key in answers:
                shown[key]["answer"] = None
            page["answeredAt"] = page["seconds"] = None
            print(f"[sessão] ERRO ao gravar {self.json_path.name}: {exc}")
            raise ResultsError("Não foi possível gravar a resposta. Tente de novo.") from exc
        self._write_csv()

    def finish(self):
        self.data["finished"] = _now()
        self._write_json()
        self._write_csv()

    # --------------------------------------------------------------- files

    def _write_json(self):
        _write(self.json_path, json.dumps(self.data, ensure_ascii=False, indent=2))

    def _write_csv(self):
        """Rewrite the whole CSV. If it can't be written (e.g. open in Excel) the test goes on:
        the answers are in the JSON, and the next write includes every row."""
        out = io.StringIO()
        writer = csv.writer(out, delimiter=";")
        writer.writerow(CSV_HEADER)
        writer.writerows(csv_rows(self.data))
        try:
            _write(self.csv_path, out.getvalue(), encoding="utf-8-sig")
        except OSError:
            print(f"[sessão] AVISO: não foi possível atualizar {self.csv_path.name}. Está aberto em outro programa?\n"
                  + (f"         O CSV está incompleto. Todas as respostas estão em {self.json_path.name}."
                     if self.finished else
                     "         Nenhuma resposta se perdeu. Feche o arquivo: ele é refeito na próxima resposta."))
