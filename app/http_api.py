"""HTTP server: serves the tablet page and the JSON API that drives the audio engine."""
import json
import mimetypes
import os
import socket
import sys
import threading
import traceback
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import paths
from .audio_engine import AudioError
from .config import find_stimulus, public_config
from .results import ResultsError, Session, saved_sessions
from .trials import build_trials
from .version import get_version

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class AppState:
    def __init__(self, cfg, engine, results_dir=None):
        self.cfg = cfg
        self.engine = engine
        self.results_dir = results_dir or paths.RESULTS_DIR
        self.public = public_config(cfg)
        # recorded with each session: program version and where the sound came out
        self.run = {"version": get_version(), **engine.describe(),
                    "sampleRates": sorted({f["samplerate"] for f in cfg["audioFiles"].values()})}
        self.user_agent = ""  # browser of the request being handled
        self.sessions = {}
        self.unknown = set()  # ids already searched for on disk without success
        self.lock = threading.RLock()

    def find_session(self, session_id):
        """Session by id: from memory, or from results/ if the program was restarted."""
        if session_id in self.sessions:
            return self.sessions[session_id]
        if not isinstance(session_id, str) or not session_id or session_id in self.unknown:
            return None
        for path, data in saved_sessions(self.cfg, self.results_dir):
            if data.get("sessionId") == session_id and not data.get("finished"):
                s = self.sessions[session_id] = Session.restore(self.cfg, path, data)
                print(f"[sessão] {s.participant}: recuperada de {path.name}")
                return s
        self.unknown.add(session_id)
        return None

    def session(self, session_id):
        s = self.find_session(session_id)
        if s is None:
            raise ApiError(HTTPStatus.NOT_FOUND, "Sessão não encontrada para este teste")
        return s

    def interrupted_session(self, participant_id):
        """The participant's latest session of this test, if it was left halfway."""
        wanted = participant_id.casefold()
        for _, data in saved_sessions(self.cfg, self.results_dir):
            answered = [bool(p["answeredAt"]) for q in data["questions"] for p in q["pages"]]
            if data["participant"].casefold() != wanted or not any(answered):
                continue
            if data["finished"] or all(answered):
                return None
            return self.find_session(data["sessionId"])
        return None

    def current_run(self):
        return {**self.run, "userAgent": self.user_agent}

    def record_resume(self, s):
        s.add_run(self.current_run())
        prog = s.progress()
        print(f"[sessão] {s.participant}: retomada com {len(prog['answered'])}/{prog['total']} respondidas\n"
              f"[sessão] navegador: {self.user_agent}")

    @staticmethod
    def describe(s):
        return {"sessionId": s.id, "participantId": s.participant, "trials": s.trials,
                "started": s.started, "finished": s.finished, **s.progress()}

    # ------------------------------------------------------------- handlers

    def get_config(self, _):
        return self.public

    def create_session(self, body):
        pid = str(body.get("participantId") or "").strip()
        if self.cfg["homeInfo"].get("askParticipantId", True) and not pid:
            raise ApiError(HTTPStatus.BAD_REQUEST, self.cfg["uiText"]["participantIdRequired"])
        if pid and not body.get("startOver"):
            interrupted = self.interrupted_session(pid)
            if interrupted:
                return {"interrupted": self.describe(interrupted)}  # the page asks what to do
        trials, seed = build_trials(self.cfg)
        sid = uuid.uuid4().hex
        self.engine.reset()
        s = Session.create(self.cfg, self.results_dir, sid, pid or "anon", trials, seed,
                           self.current_run())
        self.sessions[sid] = s
        print(f"[sessão] {s.participant}: {len(trials)} questões (semente {seed}) -> {s.csv_path.name}")
        print(f"[sessão] navegador: {self.user_agent}")
        return self.describe(s)

    def resume_session(self, body):
        """The participant chose to continue an interrupted session."""
        s = self.session(body.get("sessionId"))
        if s.finished:
            raise ApiError(HTTPStatus.CONFLICT, "Este teste já foi concluído")
        self.engine.reset()
        self.record_resume(s)
        return self.describe(s)

    def get_session(self, query):
        return self.describe(self.session(query.get("id", [""])[0]))

    def _stimulus(self, s, body):
        ti = body.get("trialIndex")
        if not isinstance(ti, int) or not 0 <= ti < len(s.trials):
            raise ApiError(HTTPStatus.BAD_REQUEST, "trialIndex inválido")
        trial = s.trials[ti]
        role, idx = body.get("role"), body.get("index")
        stim = find_stimulus(self.cfg, trial["questionIndex"], role, idx)
        if stim is None or stim["kind"] != "audio":
            raise ApiError(HTTPStatus.FORBIDDEN, "Estímulo inexistente ou sem áudio")
        if role == "test" and idx not in trial["testSignalOrder"]:
            raise ApiError(HTTPStatus.FORBIDDEN, "Este estímulo não faz parte da questão")
        return ti, trial, stim

    def play(self, body):
        s = self.session(body.get("sessionId"))
        ti, trial, stim = self._stimulus(s, body)
        q = self.cfg["questions"][trial["questionIndex"]]
        key = f"{ti}:{stim['key']}"
        position = body.get("position")
        if position is not None and (isinstance(position, bool) or not isinstance(position, (int, float))):
            raise ApiError(HTTPStatus.BAD_REQUEST, "position inválida")
        saved = self.engine.status().get("positions", {}).get(key, 0.0)
        fresh = (position if position is not None else saved) < 0.05
        if fresh and q["maxPlays"] is not None and s.plays_for(ti).get(stim["key"], 0) >= q["maxPlays"]:
            raise ApiError(HTTPStatus.CONFLICT, self.cfg["uiText"]["maxPlaysReached"])
        if not s.in_run:  # the program was restarted with the page still open
            self.record_resume(s)
        self.engine.play(key, stim["_path"], position)
        if fresh:
            s.count_play(ti, stim["key"])
        return self.status_for(s, ti)

    def pause(self, body):
        self.engine.pause()
        return self._status_from_body(body)

    def stop(self, body):
        if body.get("reset"):
            self.engine.reset()
        else:
            self.engine.stop()
        return self._status_from_body(body)

    def seek(self, body):
        position = body.get("position")
        if isinstance(position, bool) or not isinstance(position, (int, float)):
            raise ApiError(HTTPStatus.BAD_REQUEST, "position inválida")
        self.engine.seek(position)
        return self._status_from_body(body)

    def _status_from_body(self, body):
        s = self.find_session(body.get("sessionId"))
        return self.status_for(s, body.get("trialIndex"))

    def status_for(self, s, trial_index):
        st = self.engine.status()
        st.pop("positions", None)
        prefix = f"{trial_index}:"
        if st["key"] and isinstance(trial_index, int) and st["key"].startswith(prefix):
            st["stimulus"] = st["key"][len(prefix):]
        else:
            # whatever is playing belongs to another page: show nothing as active
            st["stimulus"] = None
        all_pos = self.engine.status().get("positions", {})
        st["positions"] = {k[len(prefix):]: v for k, v in all_pos.items() if k.startswith(prefix)}
        st["plays"] = s.plays_for(trial_index) if s is not None and isinstance(trial_index, int) else {}
        return st

    def get_status(self, query):
        sid = query.get("session", [None])[0]
        try:
            ti = int(query.get("trial", [""])[0])
        except ValueError:
            ti = None
        return self.status_for(self.find_session(sid), ti)

    def answer(self, body):
        s = self.session(body.get("sessionId"))
        if not s.in_run:
            self.record_resume(s)
        elapsed = body.get("elapsedMs")
        elapsed = int(elapsed) if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) else None
        try:
            s.record(body.get("trialIndex"), body.get("responses"), elapsed)
        except ResultsError as exc:
            raise ApiError(HTTPStatus.CONFLICT, str(exc)) from exc
        self.engine.reset()
        prog = s.progress()
        print(f"[sessão] {s.participant}: {len(prog['answered'])}/{prog['total']} respondidas")
        return prog

    def log(self, body):
        """JavaScript errors reported by the tablet (it has no developer tools)."""
        msg = str(body.get("message", ""))[:500]
        where = str(body.get("where", ""))[:200]
        ua = str(body.get("userAgent", ""))[:300]
        print(f"[tablet] ERRO: {msg} ({where})\n         navegador: {ua}")
        return {"ok": True}

    def finish(self, body):
        s = self.session(body.get("sessionId"))
        self.engine.reset()
        s.finish()
        print(f"[sessão] {s.participant}: concluída. Resultados em {s.csv_path.parent}")
        return {"ok": True}


ROUTES = {
    ("GET", "/api/config"): AppState.get_config,
    ("GET", "/api/session"): AppState.get_session,
    ("GET", "/api/status"): AppState.get_status,
    ("POST", "/api/session"): AppState.create_session,
    ("POST", "/api/resume"): AppState.resume_session,
    ("POST", "/api/play"): AppState.play,
    ("POST", "/api/pause"): AppState.pause,
    ("POST", "/api/stop"): AppState.stop,
    ("POST", "/api/seek"): AppState.seek,
    ("POST", "/api/answer"): AppState.answer,
    ("POST", "/api/finish"): AppState.finish,
    ("POST", "/api/log"): AppState.log,
}


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RemoteAudioTest/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep the console readable
            pass

        def _send(self, status, body, content_type, extra_headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status, obj):
            self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _api(self, method):
            url = urlparse(self.path)
            fn = ROUTES.get((method, url.path))
            if fn is None:
                return self._json(HTTPStatus.NOT_FOUND, {"error": "Rota desconhecida"})
            try:
                if method == "POST":
                    length = int(self.headers.get("Content-Length") or 0)
                    raw = self.rfile.read(length) if length else b"{}"
                    arg = json.loads(raw.decode("utf-8") or "{}")
                    if not isinstance(arg, dict):
                        raise ApiError(HTTPStatus.BAD_REQUEST, "Corpo JSON deve ser um objeto")
                else:
                    arg = parse_qs(url.query)
                with state.lock:
                    state.user_agent = (self.headers.get("User-Agent") or "")[:300]
                    result = fn(state, arg)
                self._json(HTTPStatus.OK, result)
            except ApiError as exc:
                self._json(exc.status, {"error": str(exc)})
            except AudioError as exc:
                print(f"[áudio] erro: {exc}")
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            except json.JSONDecodeError:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "JSON inválido"})
            except Exception as exc:
                traceback.print_exc()
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"Erro interno: {exc}"})

        def _static(self):
            rel = urlparse(self.path).path.lstrip("/") or "index.html"
            candidates = []
            if rel == "theme.css":
                candidates.append(paths.BASE_DIR / "theme.css")  # editable copy next to the .exe
            candidates.append(paths.WEB_DIR / rel)
            web_root = paths.WEB_DIR.resolve()
            for cand in candidates:
                cand = cand.resolve()
                allowed = cand == (paths.BASE_DIR / "theme.css").resolve() or cand.is_relative_to(web_root)
                if allowed and cand.is_file():
                    ctype = mimetypes.guess_type(cand.name)[0] or "application/octet-stream"
                    if ctype.startswith("text/"):
                        ctype += "; charset=utf-8"
                    return self._send(HTTPStatus.OK, cand.read_bytes(), ctype)
            self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain; charset=utf-8")

        def do_GET(self):
            if self.path.startswith("/api/"):
                self._api("GET")
            else:
                self._static()

        do_HEAD = do_GET

        def do_POST(self):
            self._api("POST")

    return Handler


class QuietServerMixin:
    """A tablet closing a connection mid-request (sleep, reload, Wi-Fi drop) is normal:
    don't print a traceback for it.

    Also: never share the port. HTTPServer sets SO_REUSEADDR, which on Windows lets a second
    copy of the program bind the same port and silently take part of the requests."""

    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


class QuietServer(QuietServerMixin, ThreadingHTTPServer):
    pass


class DualStackServer(QuietServerMixin, ThreadingHTTPServer):
    """Listens on IPv6 and IPv4 at once, so http://localhost (which Windows resolves to ::1
    first) answers immediately instead of after a fallback delay."""
    address_family = socket.AF_INET6

    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()


def make_server(state, host, port):
    handler = make_handler(state)
    if host in ("0.0.0.0", "", "::") and socket.has_ipv6:
        try:
            server = DualStackServer(("::", port), handler)
        except OSError:
            server = QuietServer(("0.0.0.0", port), handler)
    else:
        server = QuietServer((host, port), handler)
    server.daemon_threads = True
    return server
