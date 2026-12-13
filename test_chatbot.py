"""Unit and HTTP integration tests for the Job Recommendation Chatbot."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["JOBBOT_QUIET"] = "1"

from app import create_handler
from chatbot.engine import ChatbotEngine
from chatbot.llm import LLMClient, load_env_file
from chatbot.nlp import (
    build_skill_lookup,
    extract_experience,
    extract_location,
    extract_salary,
    extract_skills,
    extract_work_mode,
    parse_message,
)
from chatbot.recommender import load_jobs


class TestNLPExtraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.jobs = load_jobs("data/jobs.json")
        cls.lookup = build_skill_lookup(cls.jobs)

    def test_skill_aliases_and_negation(self) -> None:
        add, remove = extract_skills(
            "I use py, ts, reactjs, k8s, and postgres, without docker",
            self.lookup,
        )
        self.assertIn("Python", add)
        self.assertIn("TypeScript", add)
        self.assertIn("React", add)
        self.assertIn("Kubernetes", add)
        self.assertIn("PostgreSQL", add)
        self.assertIn("Docker", remove)
        self.assertNotIn("Docker", add)

    def test_go_disambiguation(self) -> None:
        add_false, _ = extract_skills("I want to go to the next level", self.lookup)
        self.assertNotIn("Go", add_false)

        add_true, _ = extract_skills("Experience with Golang and Docker", self.lookup)
        self.assertIn("Go", add_true)

    def test_experience_salary_location_mode(self) -> None:
        level, years = extract_experience("Senior engineer with 6+ years of experience")
        self.assertEqual(level, "Senior")
        self.assertEqual(years, 6.0)

        self.assertEqual(extract_salary("looking for $145k+ base"), 145000)
        self.assertEqual(extract_salary("at least 130,000"), 130000)
        self.assertEqual(extract_location("open to NYC or remote"), "New York")
        self.assertEqual(extract_work_mode("prefer remote only"), "Remote")

    def test_intent_parsing(self) -> None:
        self.assertEqual(parse_message("hello", self.lookup).intent, "greeting")
        self.assertEqual(parse_message("start over", self.lookup).intent, "reset")
        detail = parse_message("what skills am I missing for #2?", self.lookup)
        self.assertEqual(detail.intent, "job_detail")
        self.assertEqual(detail.target_job_ref, 2)
        self.assertTrue(detail.ask_skill_gap)


class TestChatbotEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = ChatbotEngine(db_path=":memory:")

    def test_multi_turn_refinement_and_detail(self) -> None:
        sid = "test-user-1"
        r1 = self.engine.chat(sid, "I know Python, FastAPI, PostgreSQL, Docker, 5 years exp")
        self.assertEqual(r1.intent, "search")
        self.assertTrue(len(r1.recommendations) > 0)
        self.assertIn("Python", r1.profile.skills)

        # Turn 2: refine with remote and salary
        r2 = self.engine.chat(sid, "remote only and minimum $155k")
        self.assertEqual(r2.profile.work_mode, "Remote")
        self.assertEqual(r2.profile.min_salary, 155000)
        self.assertEqual(r2.recommendations[0].job.work_mode, "Remote")

        # Turn 3: ask about #1
        r3 = self.engine.chat(sid, "tell me more about #1")
        self.assertEqual(r3.intent, "job_detail")
        self.assertEqual(len(r3.recommendations), 1)
        self.assertIn(r2.recommendations[0].job.title, r3.reply)

        # Turn 4: skill gap
        r4 = self.engine.chat(sid, "what skills am I missing for #1?")
        self.assertEqual(r4.intent, "job_detail")

        # Turn 5: reset
        r5 = self.engine.chat(sid, "reset")
        self.assertEqual(r5.intent, "reset")
        self.assertEqual(r5.profile.skills, [])

    def test_entry_level_frontend_match(self) -> None:
        resp = self.engine.chat(
            "frontend-user",
            "Entry-level developer skilled in React, JavaScript, HTML, CSS, Tailwind",
        )
        top_titles = [m.job.title for m in resp.recommendations[:3]]
        self.assertTrue(
            any("Frontend" in t or "Full Stack" in t for t in top_titles),
            f"Expected frontend/fullstack role in {top_titles}",
        )


class _FakeSocket:
    """In-memory socket shim for exercising BaseHTTPRequestHandler without TCP ports."""

    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


class TestHTTPServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = ChatbotEngine(db_path=":memory:")
        cls.handler_cls = create_handler(cls.engine)

    def _request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, str]:
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
        if payload is not None:
            headers += f"Content-Type: application/json\r\nContent-Length: {len(body_bytes)}\r\n"
        headers += "\r\n"
        sock = _FakeSocket(headers.encode("utf-8") + body_bytes)
        self.handler_cls(sock, ("127.0.0.1", 0), None)
        raw_resp = sock._wfile.getvalue().decode("utf-8")
        head, _, body = raw_resp.partition("\r\n\r\n")
        status_code = int(head.splitlines()[0].split()[1])
        return status_code, body

    def _request_json(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        status, body = self._request(method, path, payload)
        return status, json.loads(body)

    def test_end_to_end_http_flow(self) -> None:
        status, health = self._request_json("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertGreaterEqual(health["jobs_loaded"], 25)
        self.assertIn(health["llm_provider"], ("local", "gemini", "openai"))

        status, jobs_res = self._request_json("GET", "/api/jobs?work_mode=Remote")
        self.assertEqual(status, 200)
        self.assertTrue(all(j["work_mode"] == "Remote" for j in jobs_res["jobs"]))

        status, chat_res = self._request_json(
            "POST",
            "/api/chat",
            {"session_id": "http-sess", "message": "Remote Python AI LLM engineer $140k+"},
        )
        self.assertEqual(status, 200)
        self.assertGreater(len(chat_res["recommendations"]), 0)
        top_job_id = chat_res["recommendations"][0]["job"]["id"]

        # Bookmark top job
        status, saved_res = self._request_json(
            "POST",
            "/api/saved",
            {"session_id": "http-sess", "job_id": top_job_id},
        )
        self.assertEqual(status, 200)
        self.assertIn(top_job_id, saved_res["saved_job_ids"])

        # Resume analysis
        status, resume_res = self._request_json(
            "POST",
            "/api/resume",
            {
                "session_id": "http-sess-2",
                "resume_text": "Data Scientist with 3 years experience in Python, SQL, Pandas, Scikit-learn, and Tableau.",
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("Pandas", resume_res["profile"]["skills"])

        # Profile update & reset
        status, prof_res = self._request_json(
            "POST",
            "/api/profile",
            {"session_id": "http-sess", "profile": {"skills": ["Python"], "work_mode": "Remote"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(prof_res["profile"]["work_mode"], "Remote")

        status, reset_res = self._request_json(
            "POST",
            "/api/profile/reset",
            {"session_id": "http-sess"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(reset_res["profile"]["skills"], [])

        # Serve index HTML and static JS
        status, html = self._request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("JobMatch AI", html)

        status, js = self._request("GET", "/static/app.js")
        self.assertEqual(status, 200)
        self.assertIn("loadInitialState", js)


class TestLLMIntegration(unittest.TestCase):
    def test_load_env_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text(
                "# comment\nTEST_JOBBOT_KEY='secret123'\nTEST_JOBBOT_EXIST=ignored\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"TEST_JOBBOT_EXIST": "keep"}, clear=False):
                load_env_file(env_file)
                self.assertEqual(os.environ.get("TEST_JOBBOT_KEY"), "secret123")
                self.assertEqual(os.environ.get("TEST_JOBBOT_EXIST"), "keep")
            os.environ.pop("TEST_JOBBOT_KEY", None)

    def test_gemini_reply_and_fallback(self) -> None:
        class _FakeResp:
            def __init__(self, body: dict) -> None:
                self._raw = json.dumps(body).encode("utf-8")

            def read(self) -> bytes:
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake-key"}, clear=False):
            client = LLMClient()
            self.assertEqual(client.provider, "gemini")
            eng = ChatbotEngine(db_path=":memory:", llm_client=client)

            fake_body = {
                "candidates": [
                    {"content": {"parts": [{"text": "AI reply grounded in **Senior Backend Engineer**."}]}}
                ]
            }
            with patch("urllib.request.urlopen", return_value=_FakeResp(fake_body)):
                resp = eng.chat("llm-user", "Python FastAPI remote")
                self.assertIn("AI reply grounded", resp.reply)
                self.assertGreater(len(resp.recommendations), 0)

            # Fallback to local reply on API error
            with patch("urllib.request.urlopen", side_effect=RuntimeError("network down")):
                resp_fb = eng.chat("llm-user", "Python remote")
                self.assertIn("strongest match", resp_fb.reply)


if __name__ == "__main__":
    unittest.main()
