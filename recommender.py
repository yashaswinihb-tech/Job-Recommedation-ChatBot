"""Hybrid TF-IDF + multi-criteria job recommendation engine."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from .models import JobListing, JobMatch, UserProfile
from .nlp import tokenize

LEVEL_ORDER = {"Entry": 0, "Mid": 1, "Senior": 2, "Lead": 3}


def load_jobs(path: str | Path) -> list[JobListing]:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    return [JobListing.from_dict(item) for item in raw]


class JobRecommender:
    """Scores and ranks job listings against a structured candidate profile."""

    def __init__(self, jobs: list[JobListing]) -> None:
        self.jobs = jobs
        self._idf: dict[str, float] = {}
        self._job_vectors: dict[str, dict[str, float]] = {}
        self._build_tfidf_index()

    def _job_document_tokens(self, job: JobListing) -> list[str]:
        # Weight title, domain, and required skills higher in TF-IDF space
        weighted_text = " ".join(
            [
                (job.title + " ") * 3,
                (job.domain + " ") * 2,
                (" ".join(job.skills) + " ") * 3,
                " ".join(job.nice_to_have),
                job.work_mode,
                job.experience_level,
                job.location,
                job.description,
            ]
        )
        return tokenize(weighted_text)

    def _build_tfidf_index(self) -> None:
        num_docs = len(self.jobs)
        if num_docs == 0:
            return

        doc_freq: Counter[str] = Counter()
        doc_term_counts: dict[str, Counter[str]] = {}

        for job in self.jobs:
            tokens = self._job_document_tokens(job)
            counts = Counter(tokens)
            doc_term_counts[job.id] = counts
            for term in counts.keys():
                doc_freq[term] += 1

        self._idf = {
            term: math.log((1 + num_docs) / (1 + df)) + 1.0
            for term, df in doc_freq.items()
        }

        for job in self.jobs:
            counts = doc_term_counts[job.id]
            total = sum(counts.values()) or 1
            vec = {
                term: (count / total) * self._idf.get(term, 1.0)
                for term, count in counts.items()
            }
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._job_vectors[job.id] = {t: v / norm for t, v in vec.items()}

    def _profile_vector(self, profile: UserProfile) -> dict[str, float]:
        tokens: list[str] = []
        for skill in profile.skills:
            tokens.extend(tokenize(skill) * 3)
        for domain in profile.preferred_domains:
            tokens.extend(tokenize(domain) * 2)
        if profile.work_mode:
            tokens.extend(tokenize(profile.work_mode))
        if profile.experience_level:
            tokens.extend(tokenize(profile.experience_level))
        if profile.location:
            tokens.extend(tokenize(profile.location))
        tokens.extend(profile.query_terms)

        if not tokens:
            return {}

        counts = Counter(tokens)
        total = sum(counts.values()) or 1
        vec = {
            term: (count / total) * self._idf.get(term, 1.0)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    @staticmethod
    def _cosine_similarity(v1: dict[str, float], v2: dict[str, float]) -> float:
        if not v1 or not v2:
            return 0.0
        if len(v1) > len(v2):
            v1, v2 = v2, v1
        return sum(val * v2.get(term, 0.0) for term, val in v1.items())

    def recommend(self, profile: UserProfile, top_k: int = 5) -> list[JobMatch]:
        if not self.jobs:
            return []

        profile_vec = self._profile_vector(profile)
        user_skills_lower = {s.lower() for s in profile.skills}
        matches: list[JobMatch] = []

        for job in self.jobs:
            matched_skills = [
                s for s in job.skills if s.lower() in user_skills_lower
            ]
            missing_skills = [
                s for s in job.skills if s.lower() not in user_skills_lower
            ]
            nice_matched = [
                s for s in job.nice_to_have if s.lower() in user_skills_lower
            ]

            reasons: list[str] = []

            # 1. Skill score (0.0 to 1.0)
            if user_skills_lower:
                req_ratio = len(matched_skills) / max(len(job.skills), 1)
                nice_bonus = (
                    0.15 * (len(nice_matched) / max(len(job.nice_to_have), 1))
                    if job.nice_to_have
                    else 0.0
                )
                skill_score = min(1.0, req_ratio + nice_bonus)
                if matched_skills:
                    reasons.append(
                        f"Matches {len(matched_skills)}/{len(job.skills)} core skills ({', '.join(matched_skills[:4])})"
                    )
            else:
                skill_score = 0.55

            # 2. TF-IDF semantic similarity (scaled up since sparse cosine is typically 0.1 - 0.6)
            cos_sim = self._cosine_similarity(
                profile_vec, self._job_vectors.get(job.id, {})
            )
            tfidf_score = min(1.0, cos_sim * 1.9) if profile_vec else 0.5

            # 3. Domain preference score
            if profile.preferred_domains:
                if job.domain in profile.preferred_domains:
                    domain_score = 1.0
                    reasons.append(f"Matches your {job.domain} interest")
                else:
                    domain_score = 0.25
            else:
                domain_score = 0.65

            # 4. Experience fit score
            exp_score = 0.75
            if profile.experience_level or profile.years_experience is not None:
                job_lvl = LEVEL_ORDER.get(job.experience_level, 1)
                user_lvl = (
                    LEVEL_ORDER.get(profile.experience_level, 1)
                    if profile.experience_level
                    else 1
                )
                diff = abs(job_lvl - user_lvl)
                if diff == 0:
                    exp_score = 1.0
                    reasons.append(f"Fits {job.experience_level}-level experience")
                elif diff == 1:
                    exp_score = 0.65
                else:
                    exp_score = 0.15

                if profile.years_experience is not None:
                    if profile.years_experience >= job.min_years:
                        exp_score = min(1.0, exp_score + 0.15)
                    elif job.min_years - profile.years_experience <= 1:
                        exp_score = max(exp_score, 0.7)
                    else:
                        exp_score = max(0.1, exp_score - 0.25)

            # 5. Work mode & location score
            mode_score = 0.75
            if profile.work_mode:
                if job.work_mode.lower() == profile.work_mode.lower():
                    mode_score = 1.0
                    reasons.append(f"{job.work_mode} work mode match")
                elif profile.work_mode == "Remote" and job.work_mode == "Hybrid":
                    mode_score = 0.35
                else:
                    mode_score = 0.15

            if profile.location:
                if profile.location.lower() in job.location.lower():
                    mode_score = min(1.0, mode_score + 0.25)
                    reasons.append(f"Located in {job.location}")
                elif job.work_mode == "Remote" and not profile.work_mode:
                    mode_score = max(mode_score, 0.85)
                elif not profile.work_mode:
                    mode_score = 0.35

            # 6. Salary fit score
            salary_score = 0.75
            if profile.min_salary is not None:
                if job.salary_min >= profile.min_salary:
                    salary_score = 1.0
                    reasons.append(
                        f"Salary ${job.salary_min // 1000}k–${job.salary_max // 1000}k exceeds ${profile.min_salary // 1000}k target"
                    )
                elif job.salary_max >= profile.min_salary:
                    salary_score = 0.88
                    reasons.append(
                        f"Salary up to ${job.salary_max // 1000}k meets ${profile.min_salary // 1000}k target"
                    )
                else:
                    gap_ratio = (profile.min_salary - job.salary_max) / max(
                        profile.min_salary, 1
                    )
                    salary_score = max(0.05, 0.5 - gap_ratio)

            # 7. Employment type filter bonus/penalty
            emp_bonus = 0.0
            if profile.employment_type:
                if job.employment_type.lower() == profile.employment_type.lower():
                    emp_bonus = 0.06
                    reasons.append(f"{job.employment_type} position")
                else:
                    emp_bonus = -0.18

            raw_score = (
                0.38 * skill_score
                + 0.20 * tfidf_score
                + 0.12 * domain_score
                + 0.12 * exp_score
                + 0.10 * mode_score
                + 0.08 * salary_score
                + emp_bonus
            )

            # Penalize if user asked for skills/domain and job has zero skill & low text overlap
            if (
                user_skills_lower
                and not matched_skills
                and not nice_matched
                and tfidf_score < 0.25
            ):
                raw_score *= 0.65

            final_pct = max(12, min(99, round(raw_score * 100)))

            if not reasons:
                reasons.append(f"Strong overall fit in {job.domain}")

            matches.append(
                JobMatch(
                    job=job,
                    match_score=final_pct,
                    matched_skills=matched_skills,
                    missing_skills=missing_skills,
                    nice_to_have_matched=nice_matched,
                    match_reasons=reasons,
                )
            )

        matches.sort(
            key=lambda m: (m.match_score, len(m.matched_skills), -m.job.posted_days_ago),
            reverse=True,
        )
        return matches[:top_k]
