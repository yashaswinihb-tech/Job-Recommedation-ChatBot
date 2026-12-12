"""Rule-based NLP parser for extracting candidate profile, preferences, and intents."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import JobListing

# Canonical skill aliases -> canonical display name
SKILL_ALIASES: dict[str, str] = {
    "py": "Python",
    "python": "Python",
    "python3": "Python",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "es6": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "next": "Next.js",
    "nextjs": "Next.js",
    "next.js": "Next.js",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "FastAPI",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "sql": "SQL",
    "mysql": "SQL",
    "docker": "Docker",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "redis": "Redis",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "graphql": "GraphQL",
    "kafka": "Kafka",
    "tf": "Terraform",
    "terraform": "Terraform",
    "pytorch": "PyTorch",
    "torch": "PyTorch",
    "ml": "Machine Learning",
    "machine learning": "Machine Learning",
    "nlp": "NLP",
    "natural language processing": "NLP",
    "llm": "LLMs",
    "llms": "LLMs",
    "generative ai": "LLMs",
    "genai": "LLMs",
    "rag": "RAG",
    "langchain": "LangChain",
    "vector db": "Vector Databases",
    "vector database": "Vector Databases",
    "vector databases": "Vector Databases",
    "mlflow": "MLflow",
    "css": "CSS",
    "css3": "CSS",
    "html": "HTML",
    "html5": "HTML",
    "tailwind": "Tailwind CSS",
    "tailwindcss": "Tailwind CSS",
    "tailwind css": "Tailwind CSS",
    "rest": "REST APIs",
    "rest api": "REST APIs",
    "rest apis": "REST APIs",
    "playwright": "Playwright",
    "selenium": "Selenium",
    "figma": "Figma",
    "git": "Git",
    "github actions": "GitHub Actions",
    "pandas": "Pandas",
    "scikit-learn": "Scikit-learn",
    "sklearn": "Scikit-learn",
    "stats": "Statistics",
    "statistics": "Statistics",
    "data viz": "Data Visualization",
    "data visualization": "Data Visualization",
    "snowflake": "Snowflake",
    "dbt": "dbt",
    "a/b testing": "A/B Testing",
    "ab testing": "A/B Testing",
    "tableau": "Tableau",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "excel": "Excel",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
    "linux": "Linux",
    "golang": "Go",
    "go": "Go",
    "prometheus": "Prometheus",
    "grafana": "Grafana",
    "helm": "Helm",
    "spark": "Apache Spark",
    "apache spark": "Apache Spark",
    "airflow": "Airflow",
    "bigquery": "BigQuery",
    "ux": "UX Design",
    "ux design": "UX Design",
    "ui": "UI Design",
    "ui design": "UI Design",
    "user research": "User Research",
    "usability testing": "Usability Testing",
    "prototyping": "Prototyping",
    "design systems": "Design Systems",
    "accessibility": "Accessibility",
    "product management": "Product Management",
    "product strategy": "Product Strategy",
    "agile": "Agile",
    "scrum": "Agile",
    "jira": "Jira",
    "analytics": "Analytics",
    "fintech": "Fintech",
    "cybersecurity": "Cybersecurity",
    "infosec": "Cybersecurity",
    "siem": "SIEM",
    "network security": "Network Security",
    "incident response": "Incident Response",
    "splunk": "Splunk",
    "penetration testing": "Penetration Testing",
    "pentesting": "Penetration Testing",
    "iam": "IAM",
    "zero trust": "Zero Trust",
    "soc2": "SOC2",
    "react native": "React Native",
    "ios": "iOS",
    "android": "Android",
    "swift": "Swift",
    "swiftui": "SwiftUI",
    "core data": "Core Data",
    "kotlin": "Kotlin",
    "redux": "Redux",
    "grpc": "gRPC",
    "rust": "Rust",
    "c++": "C++",
    "cpp": "C++",
    "distributed systems": "Distributed Systems",
    "java": "Java",
    "spring": "Spring Boot",
    "spring boot": "Spring Boot",
    "springboot": "Spring Boot",
    "microservices": "Microservices",
    "computer vision": "Computer Vision",
    "opencv": "Computer Vision",
    "deep learning": "Deep Learning",
    "cuda": "CUDA",
    "onnx": "ONNX",
    "tensorrt": "TensorRT",
    "ros": "ROS",
    "prisma": "Prisma",
    "ray": "Ray",
}

DOMAIN_KEYWORDS: dict[str, str] = {
    "backend": "Backend Engineering",
    "back-end": "Backend Engineering",
    "server-side": "Backend Engineering",
    "frontend": "Frontend Engineering",
    "front-end": "Frontend Engineering",
    "ui engineer": "Frontend Engineering",
    "full stack": "Full Stack Engineering",
    "fullstack": "Full Stack Engineering",
    "full-stack": "Full Stack Engineering",
    "ai": "AI & Machine Learning",
    "artificial intelligence": "AI & Machine Learning",
    "machine learning": "AI & Machine Learning",
    "ml": "AI & Machine Learning",
    "mlops": "AI & Machine Learning",
    "computer vision": "AI & Machine Learning",
    "data science": "Data Science",
    "data scientist": "Data Science",
    "data analyst": "Data Science",
    "analytics": "Data Science",
    "data engineer": "Data Engineering",
    "data engineering": "Data Engineering",
    "etl": "Data Engineering",
    "devops": "DevOps & Cloud",
    "sre": "DevOps & Cloud",
    "site reliability": "DevOps & Cloud",
    "cloud": "DevOps & Cloud",
    "platform engineer": "DevOps & Cloud",
    "infrastructure": "DevOps & Cloud",
    "design": "Design",
    "designer": "Design",
    "ux": "Design",
    "ui/ux": "Design",
    "product manager": "Product Management",
    "product management": "Product Management",
    "pm": "Product Management",
    "cybersecurity": "Cybersecurity",
    "security": "Cybersecurity",
    "infosec": "Cybersecurity",
    "mobile": "Mobile Engineering",
    "ios": "Mobile Engineering",
    "android": "Mobile Engineering",
    "qa": "QA & Testing",
    "quality assurance": "QA & Testing",
    "test automation": "QA & Testing",
}

LOCATION_ALIASES: dict[str, str] = {
    "sf": "San Francisco",
    "san francisco": "San Francisco",
    "bay area": "San Francisco",
    "nyc": "New York",
    "new york": "New York",
    "manhattan": "New York",
    "la": "Los Angeles",
    "los angeles": "Los Angeles",
    "dc": "Washington, DC",
    "washington dc": "Washington, DC",
    "washington, dc": "Washington, DC",
    "seattle": "Seattle",
    "austin": "Austin",
    "boston": "Boston",
    "chicago": "Chicago",
    "denver": "Denver",
    "atlanta": "Atlanta",
    "dallas": "Dallas",
    "pittsburgh": "Pittsburgh",
    "charlotte": "Charlotte",
}

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "do",
    "find", "for", "from", "get", "have", "hello", "hey", "hi", "i", "im",
    "i'm", "in", "into", "is", "it", "job", "jobs", "know", "like", "looking",
    "me", "my", "need", "of", "on", "only", "or", "please", "prefer",
    "recommend", "recommendation", "recommendations", "role", "roles", "search",
    "show", "some", "that", "the", "to", "want", "with", "work", "working",
    "would", "you", "your",
}


@dataclass
class ParsedMessage:
    intent: str
    skills_to_add: list[str] = field(default_factory=list)
    skills_to_remove: list[str] = field(default_factory=list)
    experience_level: str | None = None
    years_experience: float | None = None
    work_mode: str | None = None
    location: str | None = None
    min_salary: int | None = None
    employment_type: str | None = None
    domains: list[str] = field(default_factory=list)
    query_terms: list[str] = field(default_factory=list)
    target_job_ref: int | str | None = None
    ask_skill_gap: bool = False


def build_skill_lookup(jobs: list[JobListing]) -> dict[str, str]:
    """Combine static aliases with every skill appearing in the job catalog."""
    lookup = dict(SKILL_ALIASES)
    for job in jobs:
        for skill in job.skills + job.nice_to_have:
            lookup.setdefault(skill.lower(), skill)
    return lookup


def _contains_phrase(text_lower: str, phrase: str) -> bool:
    """Boundary-aware check that also works for symbols like C++, Node.js, CI/CD."""
    escaped = re.escape(phrase)
    pattern = rf"(?<![a-z0-9_]){escaped}(?![a-z0-9_])"
    return re.search(pattern, text_lower) is not None


def extract_skills(
    text: str, skill_lookup: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Extract skills to add and skills explicitly negated/removed."""
    text_lower = text.lower()
    add_skills: list[str] = []
    remove_skills: list[str] = []

    # Sort longest phrases first so "spring boot" / "react native" match before shorter substrings
    sorted_aliases = sorted(skill_lookup.keys(), key=len, reverse=True)

    # Detect explicit removal clauses like "remove java" or "not react" or "without docker"
    neg_pattern = re.compile(
        r"\b(?:remove|drop|exclude|without|no|not|except)\s+([a-z0-9.+#/ -]{1,30})",
        re.IGNORECASE,
    )
    negated_spans: list[str] = [m.group(1).lower() for m in neg_pattern.finditer(text)]

    for alias in sorted_aliases:
        # Guard ambiguous short words like "go" unless standalone or "golang"
        if alias == "go":
            if not re.search(r"(?<![a-z0-9_])(go|golang)(?![a-z0-9_])", text_lower):
                continue
            # Avoid false positive on phrases like "go to" or "let's go"
            if re.search(r"\bgo\s+(?:to|back|ahead|for|on|with)\b", text_lower) and "golang" not in text_lower:
                continue
        elif not _contains_phrase(text_lower, alias):
            continue

        canonical = skill_lookup[alias]
        is_negated = any(_contains_phrase(span, alias) for span in negated_spans)
        if is_negated:
            if canonical not in remove_skills:
                remove_skills.append(canonical)
        else:
            if canonical not in add_skills:
                add_skills.append(canonical)

    return add_skills, remove_skills


def extract_experience(text: str) -> tuple[str | None, float | None]:
    """Extract experience level and numeric years of experience."""
    text_lower = text.lower()
    years: float | None = None
    level: str | None = None

    if re.search(r"\b(?:no experience|fresh grad|new grad|0 years?)\b", text_lower):
        years = 0.0
        level = "Entry"

    yr_match = re.search(
        r"\b(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b(?:\s+of\s+experience|\s+exp)?",
        text_lower,
    )
    if yr_match:
        years = float(yr_match.group(1))

    if re.search(r"\b(?:staff|principal|lead|architect)\b", text_lower):
        level = "Lead"
    elif re.search(r"\b(?:senior|sr\.?)\b", text_lower):
        level = "Senior"
    elif re.search(r"\b(?:mid[\s-]?level|intermediate|mid)\b", text_lower):
        level = "Mid"
    elif re.search(r"\b(?:junior|jr\.?|entry[\s-]?level|entry|intern|internship|associate)\b", text_lower):
        level = "Entry"

    if level is None and years is not None:
        if years < 2:
            level = "Entry"
        elif years < 4.5:
            level = "Mid"
        elif years < 7.5:
            level = "Senior"
        else:
            level = "Lead"

    return level, years


def extract_work_mode(text: str) -> str | None:
    text_lower = text.lower()
    if re.search(r"\b(?:remote|wfh|work from home|anywhere)\b", text_lower):
        return "Remote"
    if re.search(r"\bhybrid\b", text_lower):
        return "Hybrid"
    if re.search(r"\b(?:onsite|on-site|in-office|in office|in person)\b", text_lower):
        return "Onsite"
    return None


def extract_employment_type(text: str) -> str | None:
    text_lower = text.lower()
    if re.search(r"\b(?:internship|intern)\b", text_lower):
        return "Internship"
    if re.search(r"\b(?:contract|contractor|freelance)\b", text_lower):
        return "Contract"
    if re.search(r"\b(?:full[\s-]?time|ft)\b", text_lower):
        return "Full-time"
    return None


def extract_salary(text: str) -> int | None:
    text_lower = text.lower()
    # Match "$120k", "120k+", "140,000", "$150000"
    k_match = re.search(r"\$?\s*(\d{2,3})\s*k\b", text_lower)
    if k_match:
        val = int(k_match.group(1)) * 1000
        if 20000 <= val <= 1000000:
            return val

    full_match = re.search(r"\$?\s*(\d{2,3}),(\d{3})\b|\$\s*(\d{5,6})\b", text_lower)
    if full_match:
        if full_match.group(1) and full_match.group(2):
            val = int(full_match.group(1) + full_match.group(2))
        else:
            val = int(full_match.group(3))
        if 20000 <= val <= 1000000:
            return val

    return None


def extract_location(text: str) -> str | None:
    text_lower = text.lower()
    for alias in sorted(LOCATION_ALIASES.keys(), key=len, reverse=True):
        if _contains_phrase(text_lower, alias):
            return LOCATION_ALIASES[alias]
    return None


def extract_domains(text: str) -> list[str]:
    text_lower = text.lower()
    found: list[str] = []
    for kw in sorted(DOMAIN_KEYWORDS.keys(), key=len, reverse=True):
        if _contains_phrase(text_lower, kw):
            domain = DOMAIN_KEYWORDS[kw]
            if domain not in found:
                found.append(domain)
    return found


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9+#.]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOP_WORDS]


def parse_message(
    text: str, skill_lookup: dict[str, str], jobs: list[JobListing] | None = None
) -> ParsedMessage:
    """Parse a user chat message into structured intent, profile updates, and query terms."""
    cleaned = text.strip()
    lower = cleaned.lower()

    # Check reset intent
    if re.search(
        r"\b(?:start over|reset|clear profile|clear all|new search|forget everything)\b",
        lower,
    ):
        return ParsedMessage(intent="reset")

    # Check saved jobs query
    if re.search(r"\b(?:saved jobs|my saved|bookmarks|bookmarked)\b", lower):
        return ParsedMessage(intent="saved_query")

    # Check help intent
    if re.fullmatch(r"(?:help|\?|how does this work|what can you do\??)", lower):
        return ParsedMessage(intent="help")

    # Check job detail / explain / skill-gap follow-up
    ask_skill_gap = bool(
        re.search(
            r"\b(?:missing|skill gap|skills? (?:do )?i need|what should i learn|improve|upskill)\b",
            lower,
        )
    )
    ref_match = re.search(
        r"(?:#|job\s*|option\s*|number\s*)(\d+)\b|\b(first|second|third|fourth|fifth)\b",
        lower,
    )
    ordinals = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
    is_detail_phrase = bool(
        re.search(
            r"\b(?:tell me more|more about|details|explain|why did you recommend|why this|fit for)\b",
            lower,
        )
    )
    if (ref_match and (is_detail_phrase or ask_skill_gap or len(cleaned.split()) <= 6)) or (
        is_detail_phrase and not extract_skills(cleaned, skill_lookup)[0]
    ):
        target_ref: int | str | None = None
        if ref_match:
            if ref_match.group(1):
                target_ref = int(ref_match.group(1))
            elif ref_match.group(2):
                target_ref = ordinals[ref_match.group(2)]
        elif jobs:
            for job in jobs:
                if job.title.lower() in lower or job.company.lower() in lower:
                    target_ref = job.id
                    break
        if target_ref is not None or ask_skill_gap or is_detail_phrase:
            return ParsedMessage(
                intent="job_detail",
                target_job_ref=target_ref or 1,
                ask_skill_gap=ask_skill_gap,
            )

    skills_to_add, skills_to_remove = extract_skills(cleaned, skill_lookup)
    exp_level, years = extract_experience(cleaned)
    work_mode = extract_work_mode(cleaned)
    emp_type = extract_employment_type(cleaned)
    min_salary = extract_salary(cleaned)
    location = extract_location(cleaned)
    domains = extract_domains(cleaned)
    query_terms = tokenize(cleaned)

    has_any_signal = any(
        [
            skills_to_add,
            skills_to_remove,
            exp_level,
            years is not None,
            work_mode,
            emp_type,
            min_salary is not None,
            location,
            domains,
        ]
    )

    if (
        not has_any_signal
        and re.match(r"^(?:hi|hello|hey|good (?:morning|afternoon|evening)|howdy)\b", lower)
        and len(cleaned.split()) <= 5
    ):
        return ParsedMessage(intent="greeting")

    return ParsedMessage(
        intent="search",
        skills_to_add=skills_to_add,
        skills_to_remove=skills_to_remove,
        experience_level=exp_level,
        years_experience=years,
        work_mode=work_mode,
        location=location,
        min_salary=min_salary,
        employment_type=emp_type,
        domains=domains,
        query_terms=query_terms,
    )
