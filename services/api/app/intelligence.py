import re
from typing import Any

# Finite, deterministic vocabulary for this first matching iteration.
SKILLS = {
    "python": ["python"], "typescript": ["typescript"], "javascript": ["javascript"],
    "java": ["java"], "sql": ["sql", "postgresql", "mysql"], "fastapi": ["fastapi"],
    "django": ["django"], "flask": ["flask"], "react": ["react", "react.js"],
    "next.js": ["next.js", "nextjs"], "node.js": ["node.js", "nodejs"],
    "aws": ["aws", "amazon web services"], "azure": ["azure"], "gcp": ["gcp", "google cloud"],
    "docker": ["docker"], "kubernetes": ["kubernetes", "k8s"], "terraform": ["terraform"],
    "machine learning": ["machine learning", "ml"], "deep learning": ["deep learning"],
    "generative ai": ["generative ai", "genai"], "llm": ["llm", "large language model"],
    "rag": ["rag", "retrieval augmented generation"], "pytorch": ["pytorch"],
    "tensorflow": ["tensorflow"], "scikit-learn": ["scikit-learn", "sklearn"],
    "langchain": ["langchain"], "langgraph": ["langgraph"], "pandas": ["pandas"],
    "spark": ["apache spark", "pyspark"], "redis": ["redis"], "git": ["git"],
    "playwright": ["playwright"], "rest api": ["rest api", "restful api"],
    "graphql": ["graphql"], "linux": ["linux"], "c++": ["c++"], "c#": ["c#"],
}
WEIGHTS = {"skills": 30, "experience": 20, "projects": 15, "education": 10,
           "responsibilities": 10, "keywords": 10, "preferences": 5}


def _contains(text: str, phrase: str) -> bool:
    return re.search(r"(?<![\w])" + re.escape(phrase.lower()) + r"(?![\w])", text.lower()) is not None


def extract_job_requirements(description: str) -> dict[str, Any]:
    text = description.lower()
    boundary = re.search(r"\b(preferred|nice to have|nice-to-have|bonus|desired)\b", text)
    required_text = text[:boundary.start()] if boundary else text
    preferred_text = text[boundary.start():] if boundary else ""
    required, preferred = [], []
    for skill, aliases in SKILLS.items():
        if any(_contains(required_text, alias) for alias in aliases):
            required.append(skill)
        elif preferred_text and any(_contains(preferred_text, alias) for alias in aliases):
            preferred.append(skill)
    years = re.search(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:experience|exp)", text)
    return {"required_skills": sorted(required), "preferred_skills": sorted(preferred),
            "minimum_years_experience": int(years.group(1)) if years else None,
            "experience_evidence": years.group(0) if years else None,
            "requirements_extraction": "deterministic_v1"}


def calculate_match(requirements: dict[str, Any], candidate_terms: str,
                    candidate_skills: list[str] | None = None) -> dict[str, Any]:
    listed = {x.strip().lower() for x in (candidate_skills or []) if x.strip()}
    required = requirements.get("required_skills", [])
    preferred = requirements.get("preferred_skills", [])
    vocabulary = set(required + preferred)
    resume_hits = {skill for skill in vocabulary
                   if any(_contains(candidate_terms, alias) for alias in SKILLS.get(skill, [skill]))}
    listed_hits = vocabulary & listed
    evidence = resume_hits | listed_hits
    required_hits = sorted(set(required) & evidence)
    preferred_hits = sorted(set(preferred) & evidence)
    req_weight = len(required) + 0.5 * len(preferred)
    listed_coverage = ((sum(skill in listed_hits for skill in required) + 0.5 * sum(skill in listed_hits for skill in preferred)) / req_weight) if req_weight and listed else None
    resume_coverage = ((sum(skill in resume_hits for skill in required) + 0.5 * sum(skill in resume_hits for skill in preferred)) / req_weight) if req_weight and candidate_terms.strip() else None
    components = {
        "skills": {"weight": WEIGHTS["skills"], "score": round(listed_coverage * 100, 1) if listed_coverage is not None else None,
                   "matched": sorted(listed_hits), "evidence_source": "user-entered candidate skills"},
        "keywords": {"weight": WEIGHTS["keywords"], "score": round(resume_coverage * 100, 1) if resume_coverage is not None else None,
                     "matched": sorted(resume_hits), "evidence_source": "literal phrases in uploaded resume text (not field-verified)"},
        "experience": {"weight": WEIGHTS["experience"], "score": None, "reason": "Candidate experience data is not structured yet"},
        "projects": {"weight": WEIGHTS["projects"], "score": None, "reason": "Candidate project data is not structured yet"},
        "education": {"weight": WEIGHTS["education"], "score": None, "reason": "Candidate education data is not structured yet"},
        "responsibilities": {"weight": WEIGHTS["responsibilities"], "score": None, "reason": "Responsibility analysis is not available yet"},
        "preferences": {"weight": WEIGHTS["preferences"], "score": None, "reason": "Location and work preferences are not structured yet"},
    }
    assessable = [(v["weight"], v["score"]) for v in components.values() if v["score"] is not None]
    weight = sum(w for w, _ in assessable)
    score = round(sum(w * s for w, s in assessable) / weight) if weight else None
    missing = sorted(set(required) - evidence)
    warnings = [f"Required skill not evidenced: {name}" for name in missing]
    if requirements.get("minimum_years_experience") is not None:
        warnings.append(f"Job states {requirements['minimum_years_experience']}+ years experience; candidate experience is not structured for comparison")
    return {"score": score, "score_confidence": round(weight / 100, 2), "assessed_weight_percent": weight,
            "components": components, "matched_skills": sorted(evidence), "missing_required_skills": missing,
            "eligibility": "review_required",
            "eligibility_warnings": warnings,
            "eligibility_assessment": "Automated extraction is incomplete; compare all requirements with the original job description.",
            "semantic_similarity": None,
            "explanation": "Score uses user-entered skill and literal resume phrase overlap only. Unavailable components are excluded; no semantic model was used."}
