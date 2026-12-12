"""Stateful conversational engine and SQLite session store for the Job Recommendation Chatbot."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .llm import LLMClient, load_env_file
from .models import ChatMessage, ChatResponse, JobListing, JobMatch, UserProfile
from .nlp import build_skill_lookup, parse_message
from .recommender import JobRecommender, load_jobs


@dataclass
class SessionState:
    session_id: str
    profile: UserProfile = field(default_factory=UserProfile)
    history: list[dict[str, Any]] = field(default_factory=list)
    last_recommendation_ids: list[str] = field(default_factory=list)
    saved_job_ids: list[str] = field(default_factory=list)


class ChatbotEngine:
    """Manages conversations, candidate profiles, job recommendations, and persistence."""

    def __init__(
        self,
        jobs_path: str | Path | None = None,
        db_path: str | Path | None = None,
        llm_client: LLMClient | None = None,
    ) -> None:
        base_dir = Path(__file__).resolve().parent.parent
        load_env_file(base_dir / ".env")
        self.llm = llm_client or LLMClient()
        self.jobs_path = Path(jobs_path) if jobs_path else base_dir / "data" / "jobs.json"
        self.jobs: list[JobListing] = load_jobs(self.jobs_path)
        self.jobs_by_id: dict[str, JobListing] = {j.id: j for j in self.jobs}
        self.skill_lookup = build_skill_lookup(self.jobs)
        self.recommender = JobRecommender(self.jobs)

        self._lock = threading.Lock()
        self.db_path = str(db_path) if db_path else str(base_dir / "data" / "sessions.db")
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._init_db()

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    state_json TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self._conn.commit()

    def get_session(self, session_id: str) -> SessionState:
        with self._lock:
            row = self._conn.execute(
                "SELECT state_json FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if not row:
            return SessionState(session_id=session_id)
        data = json.loads(row[0])
        return SessionState(
            session_id=session_id,
            profile=UserProfile.from_dict(data.get("profile", {})),
            history=list(data.get("history", [])),
            last_recommendation_ids=list(data.get("last_recommendation_ids", [])),
            saved_job_ids=list(data.get("saved_job_ids", [])),
        )

    def _save_session(self, state: SessionState) -> None:
        payload = json.dumps(
            {
                "profile": state.profile.to_dict(),
                "history": state.history[-40:],
                "last_recommendation_ids": state.last_recommendation_ids,
                "saved_job_ids": state.saved_job_ids,
            }
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (session_id, state_json, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(session_id) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (state.session_id, payload),
            )
            self._conn.commit()

    def reset_session(self, session_id: str) -> SessionState:
        state = self.get_session(session_id)
        saved = state.saved_job_ids
        fresh = SessionState(session_id=session_id, saved_job_ids=saved)
        self._save_session(fresh)
        return fresh

    def update_profile_fields(
        self, session_id: str, updates: dict[str, Any]
    ) -> SessionState:
        state = self.get_session(session_id)
        p = state.profile
        if "skills" in updates and isinstance(updates["skills"], list):
            p.skills = [str(s) for s in updates["skills"]]
        if "work_mode" in updates:
            p.work_mode = updates["work_mode"] or None
        if "experience_level" in updates:
            p.experience_level = updates["experience_level"] or None
        if "min_salary" in updates:
            val = updates["min_salary"]
            p.min_salary = int(val) if val not in (None, "", 0) else None
        if "location" in updates:
            p.location = updates["location"] or None
        if "employment_type" in updates:
            p.employment_type = updates["employment_type"] or None
        if "preferred_domains" in updates and isinstance(updates["preferred_domains"], list):
            p.preferred_domains = [str(d) for d in updates["preferred_domains"]]
        self._save_session(state)
        return state

    def toggle_saved_job(self, session_id: str, job_id: str) -> list[str]:
        if job_id not in self.jobs_by_id:
            return self.get_session(session_id).saved_job_ids
        state = self.get_session(session_id)
        if job_id in state.saved_job_ids:
            state.saved_job_ids.remove(job_id)
        else:
            state.saved_job_ids.append(job_id)
        self._save_session(state)
        return list(state.saved_job_ids)

    def get_saved_jobs(self, session_id: str) -> list[JobListing]:
        state = self.get_session(session_id)
        return [
            self.jobs_by_id[jid]
            for jid in state.saved_job_ids
            if jid in self.jobs_by_id
        ]

    def process_resume(self, session_id: str, resume_text: str) -> ChatResponse:
        """Analyze pasted resume text, populate profile, and return tailored matches."""
        cleaned = resume_text.strip()
        if not cleaned:
            state = self.get_session(session_id)
            return ChatResponse(
                reply="Please paste some resume or bio text so I can extract your skills and experience.",
                intent="help",
                profile=state.profile,
                recommendations=[],
                suggested_prompts=["Remote Python & AI roles", "Entry-level React jobs"],
            )
        return self.chat(
            session_id,
            f"Analyze my resume and recommend jobs:\n{cleaned}",
            is_resume=True,
        )

    def chat(
        self, session_id: str, message: str, *, is_resume: bool = False
    ) -> ChatResponse:
        state = self.get_session(session_id)
        parsed = parse_message(message, self.skill_lookup, self.jobs)

        if parsed.intent == "reset":
            state = self.reset_session(session_id)
            reply = (
                "I've cleared your search profile so we can start fresh. "
                "Tell me your skills, experience level, preferred work mode (Remote/Hybrid/Onsite), or target salary!"
            )
            suggestions = [
                "Remote Python & FastAPI roles $140k+",
                "Entry-level React & TypeScript jobs",
                "Senior DevOps with AWS and Kubernetes",
            ]
            self._append_history(state, message, reply, [])
            return ChatResponse(
                reply=reply,
                intent="reset",
                profile=state.profile,
                recommendations=[],
                suggested_prompts=suggestions,
            )

        if parsed.intent == "greeting" and not state.profile.has_criteria():
            reply = (
                "Hi! I'm your Job Recommendation Assistant. Tell me about your skills, "
                "years of experience, preferred location or work mode (Remote/Hybrid/Onsite), "
                "or paste your resume — and I'll match you with the best roles and explain why they fit."
            )
            suggestions = [
                "I know Python, SQL, and ML with 3 years experience",
                "Remote Frontend React jobs above $110k",
                "Entry-level or internship software roles",
            ]
            self._append_history(state, message, reply, [])
            return ChatResponse(
                reply=reply,
                intent="greeting",
                profile=state.profile,
                recommendations=[],
                suggested_prompts=suggestions,
            )

        if parsed.intent == "help":
            reply = (
                "Here is how I can help:\n"
                "• **Describe your background**: e.g. *\"3 years Python, PyTorch, Docker, looking for remote AI roles $140k+\"*\n"
                "• **Refine iteratively**: follow up with *\"make it hybrid in NYC\"* or *\"remove Docker\"*\n"
                "• **Inspect matches & skill gaps**: ask *\"tell me more about #1\"* or *\"what skills am I missing for #2?\"*\n"
                "• **Paste your resume**: click **Paste Resume** to auto-extract your skills and rank matching jobs."
            )
            self._append_history(state, message, reply, [])
            return ChatResponse(
                reply=reply,
                intent="help",
                profile=state.profile,
                recommendations=[],
                suggested_prompts=[
                    "Remote Python & AI roles",
                    "Product Manager roles in New York",
                    "Show me entry-level roles",
                ],
            )

        if parsed.intent == "saved_query":
            saved = self.get_saved_jobs(session_id)
            if not saved:
                reply = "You haven't bookmarked any jobs yet. Click the bookmark button on any recommendation card to save it!"
                recs: list[JobMatch] = []
            else:
                reply = f"You have **{len(saved)}** saved job(s):"
                recs = [
                    JobMatch(
                        job=j,
                        match_score=100,
                        matched_skills=[s for s in j.skills if s in state.profile.skills],
                        missing_skills=[s for s in j.skills if s not in state.profile.skills],
                        nice_to_have_matched=[],
                        match_reasons=["Saved to your bookmarks"],
                    )
                    for j in saved
                ]
            self._append_history(state, message, reply, recs)
            return ChatResponse(
                reply=reply,
                intent="saved_query",
                profile=state.profile,
                recommendations=recs,
                suggested_prompts=["Find more roles like my saved jobs", "Start over"],
            )

        if parsed.intent == "job_detail":
            return self._handle_job_detail(state, message, parsed.target_job_ref, parsed.ask_skill_gap)

        # Otherwise: search / incremental profile update
        profile = state.profile
        added_notes: list[str] = []

        for skill in parsed.skills_to_add:
            if skill not in profile.skills:
                profile.skills.append(skill)
                added_notes.append(skill)

        for skill in parsed.skills_to_remove:
            if skill in profile.skills:
                profile.skills.remove(skill)

        if parsed.experience_level:
            profile.experience_level = parsed.experience_level
        if parsed.years_experience is not None:
            profile.years_experience = parsed.years_experience
        if parsed.work_mode:
            profile.work_mode = parsed.work_mode
        if parsed.location:
            profile.location = parsed.location
        if parsed.min_salary is not None:
            profile.min_salary = parsed.min_salary
        if parsed.employment_type:
            profile.employment_type = parsed.employment_type
        if parsed.domains:
            for d in parsed.domains:
                if d not in profile.preferred_domains:
                    profile.preferred_domains.append(d)

        # Keep bounded query terms for TF-IDF context
        for term in parsed.query_terms:
            if term not in profile.query_terms:
                profile.query_terms.append(term)
        profile.query_terms = profile.query_terms[-40:]

        recommendations = self.recommender.recommend(profile, top_k=5)
        state.last_recommendation_ids = [m.job.id for m in recommendations]

        llm_reply = self.llm.generate_reply(
            message, profile, recommendations, state.history
        )
        reply = llm_reply or self._format_search_reply(
            profile, recommendations, is_resume=is_resume
        )
        suggestions = self._build_suggested_prompts(profile, recommendations)

        self._append_history(state, message, reply, recommendations)
        return ChatResponse(
            reply=reply,
            intent="search",
            profile=profile,
            recommendations=recommendations,
            suggested_prompts=suggestions,
        )

    def _handle_job_detail(
        self,
        state: SessionState,
        raw_message: str,
        target_ref: int | str | None,
        ask_skill_gap: bool,
    ) -> ChatResponse:
        target_job: JobListing | None = None
        if isinstance(target_ref, str) and target_ref in self.jobs_by_id:
            target_job = self.jobs_by_id[target_ref]
        elif isinstance(target_ref, int) and state.last_recommendation_ids:
            idx = target_ref - 1
            if 0 <= idx < len(state.last_recommendation_ids):
                target_job = self.jobs_by_id.get(state.last_recommendation_ids[idx])

        if target_job is None:
            if state.last_recommendation_ids:
                target_job = self.jobs_by_id.get(state.last_recommendation_ids[0])
            else:
                reply = (
                    "I haven't recommended any jobs in this session yet. "
                    "Share your skills or desired role first, and then ask about any match!"
                )
                self._append_history(state, raw_message, reply, [])
                return ChatResponse(
                    reply=reply,
                    intent="job_detail",
                    profile=state.profile,
                    recommendations=[],
                    suggested_prompts=["Remote Python roles", "Frontend React jobs"],
                )

        # Re-use full recommender for accurate TF-IDF score
        all_scored = self.recommender.recommend(state.profile, top_k=len(self.jobs))
        single_rec = all_scored[0]
        for m in all_scored:
            if m.job.id == target_job.id:
                single_rec = m
                break

        if ask_skill_gap:
            if single_rec.missing_skills:
                gap_text = ", ".join(single_rec.missing_skills)
                nice_text = (
                    f" Nice-to-have skills include: {', '.join(target_job.nice_to_have)}."
                    if target_job.nice_to_have
                    else ""
                )
                reply = (
                    f"For **{target_job.title}** at **{target_job.company}** ({single_rec.match_score}% match):\n"
                    f"• **You already match**: {', '.join(single_rec.matched_skills) or 'General domain alignment'}\n"
                    f"• **Skills to build / highlight**: {gap_text}.{nice_text}"
                )
            else:
                reply = (
                    f"Great news! Your profile already covers **all core skills** required for "
                    f"**{target_job.title}** at **{target_job.company}**: {', '.join(target_job.skills)}."
                )
        else:
            salary_str = f"${target_job.salary_min:,}–${target_job.salary_max:,} {target_job.currency}"
            reasons_str = "; ".join(single_rec.match_reasons)
            highlights_str = ", ".join(target_job.highlights)
            reply = (
                f"**{target_job.title}** at **{target_job.company}** — **{single_rec.match_score}% match**\n"
                f"• **Setup**: {target_job.work_mode} · {target_job.location} · {target_job.experience_level} ({target_job.min_years}+ yrs)\n"
                f"• **Compensation**: {salary_str} ({target_job.employment_type})\n"
                f"• **About**: {target_job.description}\n"
                f"• **Why it matches**: {reasons_str}\n"
                f"• **Highlights**: {highlights_str}"
            )
            if single_rec.missing_skills:
                reply += f"\n• **Skills to brush up on**: {', '.join(single_rec.missing_skills)}"

        llm_reply = self.llm.generate_reply(
            raw_message, state.profile, [single_rec], state.history
        )
        if llm_reply:
            reply = llm_reply

        self._append_history(state, raw_message, reply, [single_rec])
        return ChatResponse(
            reply=reply,
            intent="job_detail",
            profile=state.profile,
            recommendations=[single_rec],
            suggested_prompts=[
                "What skills am I missing for #1?",
                "Show me remote roles only",
                "Find higher paying roles $150k+",
            ],
        )

    def _format_search_reply(
        self,
        profile: UserProfile,
        recommendations: list[JobMatch],
        *,
        is_resume: bool = False,
    ) -> str:
        summary_parts: list[str] = []
        if profile.skills:
            summary_parts.append(f"skills in **{', '.join(profile.skills[:6])}**" + ("..." if len(profile.skills) > 6 else ""))
        if profile.experience_level:
            yr = f" ({int(profile.years_experience) if profile.years_experience is not None and profile.years_experience.is_integer() else profile.years_experience} yrs)" if profile.years_experience is not None else ""
            summary_parts.append(f"**{profile.experience_level}** level{yr}")
        if profile.work_mode:
            summary_parts.append(f"**{profile.work_mode}** work")
        if profile.location:
            summary_parts.append(f"location near **{profile.location}**")
        if profile.min_salary:
            summary_parts.append(f"**${profile.min_salary // 1000}k+** salary")

        prefix = "I analyzed your resume and updated your profile" if is_resume else "Here are your top matches"
        if summary_parts:
            header = f"{prefix} based on " + ", ".join(summary_parts) + "."
        else:
            header = f"{prefix} across our open roles."

        if not recommendations:
            return header + " No matching roles were found — try broadening your filters."

        top = recommendations[0]
        return (
            f"{header}\n\n"
            f"Your strongest match is **{top.job.title}** at **{top.job.company}** "
            f"(**{top.match_score}% match**, ${top.job.salary_min // 1000}k–${top.job.salary_max // 1000}k). "
            "Ask about any role (e.g. *\"tell me more about #1\"*) or refine your preferences anytime!"
        )

    @staticmethod
    def _build_suggested_prompts(
        profile: UserProfile, recommendations: list[JobMatch]
    ) -> list[str]:
        prompts: list[str] = []
        if recommendations:
            prompts.append("Tell me more about #1")
            if recommendations[0].missing_skills:
                prompts.append("What skills am I missing for #1?")
        if not profile.work_mode:
            prompts.append("Filter to Remote jobs only")
        if profile.min_salary is None:
            prompts.append("Minimum salary $130k+")
        if len(prompts) < 3:
            prompts.append("Start over")
        return prompts[:3]

    def _append_history(
        self,
        state: SessionState,
        user_msg: str,
        assistant_msg: str,
        recommendations: list[JobMatch],
    ) -> None:
        state.history.append({"role": "user", "content": user_msg})
        state.history.append(
            {
                "role": "assistant",
                "content": assistant_msg,
                "recommendations": [r.to_dict() for r in recommendations],
            }
        )
        self._save_session(state)
