"""Data models for the Job Recommendation Chatbot."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class JobListing:
    id: str
    title: str
    company: str
    location: str
    work_mode: str
    experience_level: str
    min_years: int
    salary_min: int
    salary_max: int
    currency: str
    employment_type: str
    domain: str
    skills: list[str]
    nice_to_have: list[str]
    description: str
    highlights: list[str]
    posted_days_ago: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "JobListing":
        return cls(
            id=str(data["id"]),
            title=str(data["title"]),
            company=str(data["company"]),
            location=str(data["location"]),
            work_mode=str(data["work_mode"]),
            experience_level=str(data["experience_level"]),
            min_years=int(data.get("min_years", 0)),
            salary_min=int(data.get("salary_min", 0)),
            salary_max=int(data.get("salary_max", 0)),
            currency=str(data.get("currency", "USD")),
            employment_type=str(data.get("employment_type", "Full-time")),
            domain=str(data.get("domain", "")),
            skills=list(data.get("skills", [])),
            nice_to_have=list(data.get("nice_to_have", [])),
            description=str(data.get("description", "")),
            highlights=list(data.get("highlights", [])),
            posted_days_ago=int(data.get("posted_days_ago", 0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UserProfile:
    skills: list[str] = field(default_factory=list)
    experience_level: str | None = None
    years_experience: float | None = None
    work_mode: str | None = None
    location: str | None = None
    min_salary: int | None = None
    employment_type: str | None = None
    preferred_domains: list[str] = field(default_factory=list)
    query_terms: list[str] = field(default_factory=list)

    def has_criteria(self) -> bool:
        return bool(
            self.skills
            or self.experience_level
            or self.years_experience is not None
            or self.work_mode
            or self.location
            or self.min_salary is not None
            or self.employment_type
            or self.preferred_domains
            or self.query_terms
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "UserProfile":
        return cls(
            skills=list(data.get("skills", [])),
            experience_level=data.get("experience_level"),
            years_experience=data.get("years_experience"),
            work_mode=data.get("work_mode"),
            location=data.get("location"),
            min_salary=data.get("min_salary"),
            employment_type=data.get("employment_type"),
            preferred_domains=list(data.get("preferred_domains", [])),
            query_terms=list(data.get("query_terms", [])),
        )


@dataclass
class JobMatch:
    job: JobListing
    match_score: int
    matched_skills: list[str]
    missing_skills: list[str]
    nice_to_have_matched: list[str]
    match_reasons: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "job": self.job.to_dict(),
            "match_score": self.match_score,
            "matched_skills": self.matched_skills,
            "missing_skills": self.missing_skills,
            "nice_to_have_matched": self.nice_to_have_matched,
            "match_reasons": self.match_reasons,
        }


@dataclass
class ChatMessage:
    role: str
    content: str
    recommendations: list[JobMatch] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "content": self.content,
            "recommendations": [r.to_dict() for r in self.recommendations],
        }


@dataclass
class ChatResponse:
    reply: str
    intent: str
    profile: UserProfile
    recommendations: list[JobMatch] = field(default_factory=list)
    suggested_prompts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "reply": self.reply,
            "intent": self.intent,
            "profile": self.profile.to_dict(),
            "recommendations": [r.to_dict() for r in self.recommendations],
            "suggested_prompts": self.suggested_prompts,
        }
