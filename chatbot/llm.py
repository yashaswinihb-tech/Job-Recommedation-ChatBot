"""Optional LLM integration (Gemini & OpenAI-compatible) using only the Python standard library."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .models import JobMatch, UserProfile


def load_env_file(env_path: str | Path) -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ without overwriting existing vars."""
    path = Path(env_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            os.environ.setdefault(key, val)


class LLMClient:
    """Generates natural conversational replies grounded in recommended job matches."""

    def __init__(self, timeout: float = 12.0) -> None:
        self.timeout = timeout

    @property
    def gemini_api_key(self) -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip()

    @property
    def openai_api_key(self) -> str:
        return os.environ.get("OPENAI_API_KEY", "").strip()

    @property
    def provider(self) -> str:
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "local"

    @property
    def is_configured(self) -> bool:
        return self.provider != "local"

    def _build_prompt(
        self,
        user_message: str,
        profile: UserProfile,
        recommendations: list[JobMatch],
        history: list[dict[str, Any]],
    ) -> tuple[str, str]:
        system_instruction = (
            "You are JobMatch AI, a concise, helpful career and job recommendation assistant. "
            "Always base job recommendations strictly on the Grounded Job Matches provided below — "
            "never invent job titles, companies, or salaries not listed there. "
            "Highlight why the top match(es) fit, mention key skill gaps constructively if relevant, "
            "and keep replies crisp (2-5 short sentences or concise bullets). Use **bold** sparingly for job titles/companies."
        )

        rec_lines: list[str] = []
        for idx, rec in enumerate(recommendations[:5], start=1):
            j = rec.job
            rec_lines.append(
                f"#{idx}: {j.title} at {j.company} | {rec.match_score}% match | "
                f"{j.work_mode} | {j.location} | ${j.salary_min:,}-${j.salary_max:,} | "
                f"Matched skills: {', '.join(rec.matched_skills) or 'None'} | "
                f"Missing core skills: {', '.join(rec.missing_skills) or 'None'}"
            )

        recent_turns = []
        for item in history[-6:]:
            role = "User" if item.get("role") == "user" else "Assistant"
            recent_turns.append(f"{role}: {item.get('content', '')[:300]}")

        user_prompt = (
            f"Candidate Profile:\n"
            f"- Skills: {', '.join(profile.skills) or 'Not specified'}\n"
            f"- Level: {profile.experience_level or 'Any'} (years: {profile.years_experience})\n"
            f"- Work mode: {profile.work_mode or 'Any'} | Location: {profile.location or 'Any'}\n"
            f"- Min salary: {profile.min_salary or 'Any'}\n\n"
            f"Grounded Job Matches:\n"
            + ("\n".join(rec_lines) if rec_lines else "None")
            + ("\n\nRecent Conversation:\n" + "\n".join(recent_turns) if recent_turns else "")
            + f"\n\nLatest User Message: {user_message}"
        )
        return system_instruction, user_prompt

    def generate_reply(
        self,
        user_message: str,
        profile: UserProfile,
        recommendations: list[JobMatch],
        history: list[dict[str, Any]],
    ) -> str | None:
        """Return an LLM-generated reply, or None if unconfigured or on error."""
        if not self.is_configured:
            return None

        system_instruction, user_prompt = self._build_prompt(
            user_message, profile, recommendations, history
        )
        try:
            if self.provider == "gemini":
                return self._call_gemini(system_instruction, user_prompt)
            if self.provider == "openai":
                return self._call_openai(system_instruction, user_prompt)
        except Exception:
            return None
        return None

    def _call_gemini(self, system_instruction: str, user_prompt: str) -> str | None:
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={self.gemini_api_key}"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 450},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or None

    def _call_openai(self, system_instruction: str, user_prompt: str) -> str | None:
        base_url = (
            os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
            .strip()
            .rstrip("/")
        )
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        url = f"{base_url}/chat/completions"
        payload = {
            "model": model,
            "temperature": 0.4,
            "max_tokens": 450,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.openai_api_key}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        choices = data.get("choices") or []
        if not choices:
            return None
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        return content or None
