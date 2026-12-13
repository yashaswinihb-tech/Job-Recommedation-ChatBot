"""Web server for the Job Recommendation Chatbot."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import socket
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from chatbot.engine import ChatbotEngine

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


def create_handler(engine: ChatbotEngine):
    """Create a request handler bound to a ChatbotEngine instance."""

    class ChatbotRequestHandler(BaseHTTPRequestHandler):
        server_version = "JobBotHTTP/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            # Keep console logs concise
            if os.environ.get("JOBBOT_QUIET") != "1":
                super().log_message(format, *args)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {}

        def _serve_static(self, rel_path: str) -> None:
            safe_rel = rel_path.lstrip("/") or "index.html"
            target = (STATIC_DIR / safe_rel).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            mime_type, _ = mimetypes.guess_type(str(target))
            content_type = mime_type or "application/octet-stream"
            if content_type.startswith("text/") or content_type in (
                "application/javascript",
                "application/json",
            ):
                content_type += "; charset=utf-8"

            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)

            if path == "/api/health":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "jobs_loaded": len(engine.jobs),
                        "llm_provider": engine.llm.provider,
                    },
                )
                return

            if path == "/api/jobs":
                q = (query.get("q", [""])[0] or "").strip().lower()
                work_mode = (query.get("work_mode", [""])[0] or "").strip().lower()
                level = (query.get("level", [""])[0] or "").strip().lower()
                domain = (query.get("domain", [""])[0] or "").strip().lower()

                filtered = []
                for job in engine.jobs:
                    if work_mode and job.work_mode.lower() != work_mode:
                        continue
                    if level and job.experience_level.lower() != level:
                        continue
                    if domain and job.domain.lower() != domain:
                        continue
                    if q:
                        haystack = " ".join(
                            [job.title, job.company, job.domain, job.location, " ".join(job.skills), job.description]
                        ).lower()
                        if q not in haystack:
                            continue
                    filtered.append(job.to_dict())

                self._send_json(
                    HTTPStatus.OK,
                    {"jobs": filtered, "total": len(filtered)},
                )
                return

            if path == "/api/session":
                session_id = (query.get("session_id", ["default"])[0] or "default").strip()
                state = engine.get_session(session_id)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "session_id": session_id,
                        "profile": state.profile.to_dict(),
                        "history": state.history,
                        "saved_job_ids": state.saved_job_ids,
                        "saved_jobs": [j.to_dict() for j in engine.get_saved_jobs(session_id)],
                    },
                )
                return

            if path == "/api/saved":
                session_id = (query.get("session_id", ["default"])[0] or "default").strip()
                saved = engine.get_saved_jobs(session_id)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "saved_job_ids": [j.id for j in saved],
                        "saved_jobs": [j.to_dict() for j in saved],
                    },
                )
                return

            if path == "/":
                self._serve_static("index.html")
                return

            if path.startswith("/static/"):
                self._serve_static(path[len("/static/"):])
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            body = self._read_json_body()
            session_id = str(body.get("session_id") or "default")

            if path == "/api/chat":
                message = str(body.get("message") or "").strip()
                if not message:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Field 'message' is required."},
                    )
                    return
                resp = engine.chat(session_id, message)
                state = engine.get_session(session_id)
                payload = resp.to_dict()
                payload["saved_job_ids"] = state.saved_job_ids
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/resume":
                resume_text = str(body.get("resume_text") or "").strip()
                if not resume_text:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Field 'resume_text' is required."},
                    )
                    return
                resp = engine.process_resume(session_id, resume_text)
                state = engine.get_session(session_id)
                payload = resp.to_dict()
                payload["saved_job_ids"] = state.saved_job_ids
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/api/profile":
                updates = body.get("profile")
                if not isinstance(updates, dict):
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Field 'profile' object is required."},
                    )
                    return
                state = engine.update_profile_fields(session_id, updates)
                recs = (
                    engine.recommender.recommend(state.profile, top_k=5)
                    if state.profile.has_criteria()
                    else []
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "profile": state.profile.to_dict(),
                        "recommendations": [r.to_dict() for r in recs],
                    },
                )
                return

            if path == "/api/profile/reset":
                state = engine.reset_session(session_id)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "profile": state.profile.to_dict(),
                        "history": state.history,
                        "saved_job_ids": state.saved_job_ids,
                    },
                )
                return

            if path == "/api/saved":
                job_id = str(body.get("job_id") or "").strip()
                if not job_id:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "Field 'job_id' is required."},
                    )
                    return
                saved_ids = engine.toggle_saved_job(session_id, job_id)
                saved_jobs = [j.to_dict() for j in engine.get_saved_jobs(session_id)]
                self._send_json(
                    HTTPStatus.OK,
                    {"saved_job_ids": saved_ids, "saved_jobs": saved_jobs},
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    return ChatbotRequestHandler


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _get_lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except OSError:
        pass
    return None


def create_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    engine: ChatbotEngine | None = None,
) -> ThreadingHTTPServer:
    eng = engine or ChatbotEngine()
    handler = create_handler(eng)
    return ReusableThreadingHTTPServer((host, port), handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Job Recommendation Chatbot server.")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = parser.parse_args()

    engine = ChatbotEngine()
    server = create_server(host=args.host, port=args.port, engine=engine)
    print(f"Job Recommendation Chatbot running on http://127.0.0.1:{args.port} (this PC)", flush=True)
    if args.host in ("0.0.0.0", "::", ""):
        lan_ip = _get_lan_ip()
        if lan_ip:
            print(f"Phone / same Wi-Fi URL: http://{lan_ip}:{args.port}", flush=True)
    print(f"AI reply mode: {engine.llm.provider}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.shutdown()


if __name__ == "__main__":
    main()
