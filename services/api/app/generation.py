import hashlib
import re
import textwrap
from collections import Counter
from pathlib import Path

from app.intelligence import SKILLS, _contains

SECTION_NAMES = {
    "summary": ("summary", "professional summary", "profile", "objective"),
    "skills": ("skills", "technical skills", "core competencies", "technical expertise"),
    "experience": ("experience", "work experience", "employment", "professional experience"),
    "projects": ("projects", "selected projects", "personal projects", "academic projects"),
    "education": ("education", "academic background"),
    "certifications": ("certifications", "licenses", "certificates"),
}


def section_kind(line: str) -> str | None:
    normalized = re.sub(r"[^a-z ]", "", line.lower()).strip()
    for kind, names in SECTION_NAMES.items():
        if normalized in names:
            return kind
    return None


def tailor_text(source: str, requirements: dict) -> tuple[str, dict]:
    """Reorder detected resume sections by explicit job phrase overlap; retain all source text."""
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[dict] = []
    preamble: list[str] = []
    current = None
    for line in lines:
        kind = section_kind(line)
        if kind:
            if current:
                blocks.append(current)
            elif preamble:
                blocks.append({"kind": "preamble", "lines": preamble, "original_order": -1})
                preamble = []
            current = {"kind": kind, "lines": [line], "original_order": len(blocks)}
        elif current is not None:
            current["lines"].append(line)
        else:
            preamble.append(line)
    if current:
        blocks.append(current)
    elif preamble:
        blocks.append({"kind": "preamble", "lines": preamble, "original_order": -1})

    relevant = sorted(set(requirements.get("required_skills", []) + requirements.get("preferred_skills", [])))
    for block in blocks:
        content = "\n".join(block["lines"])
        block["matched_keywords"] = [skill for skill in relevant
                                     if any(_contains(content, alias) for alias in SKILLS.get(skill, [skill]))]
    head = [b for b in blocks if b["kind"] == "preamble"]
    body = [b for b in blocks if b["kind"] != "preamble"]
    # Keep stable order on ties. No bullet, claim, or metric is rewritten or removed.
    body.sort(key=lambda b: (-len(b["matched_keywords"]), b["original_order"]))
    ordered = head + body
    source_normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    rendered = "\n".join("\n".join(b["lines"]) for b in ordered)
    if Counter(rendered.split("\n")) != Counter(source_normalized.split("\n")):
        raise ValueError("Resume tailoring changed source content unexpectedly")
    report = {
        "method": "section_reorder_by_literal_job_keywords_v1",
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "tailored_sha256": hashlib.sha256(rendered.encode("utf-8")).hexdigest(),
        "content_rewritten": False,
        "source_sections": [b["kind"] for b in blocks],
        "tailored_sections": [b["kind"] for b in ordered],
        "section_keyword_evidence": [{"section": b["kind"], "matched_keywords": b["matched_keywords"]} for b in ordered],
        "matched_job_keywords": sorted({word for b in blocks for word in b["matched_keywords"]}),
        "missing_job_keywords": sorted(set(requirements.get("required_skills", [])) -
                                        {word for b in blocks for word in b["matched_keywords"]}),
        "limitations": "Literal section keyword matching only; candidate claims remain verbatim and should be reviewed.",
    }
    return rendered, report


def write_docx(path: Path, title: str, content: str) -> None:
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=1)
    for line in content.splitlines():
        doc.add_paragraph(line)
    doc.save(path)


def write_pdf(path: Path, title: str, content: str) -> None:
    import pymupdf as fitz

    document = fitz.open()
    lines = [title, ""]
    for line in content.splitlines():
        lines.extend(textwrap.wrap(line, width=92, replace_whitespace=False) or [""])
    for start in range(0, len(lines), 48):
        page = document.new_page()
        page.insert_text((54, 54), "\n".join(lines[start:start + 48]), fontsize=10, lineheight=14)
    document.save(path)
    document.close()


def write_latex(path: Path, title: str, content: str) -> None:
    def esc(text: str) -> str:
        replacements = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
                        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
                        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
        return "".join(replacements.get(char, char) for char in text)
    paragraphs = "\n".join(esc(line) + "\\\\" for line in content.splitlines())
    path.write_text("\\documentclass[11pt]{article}\n\\usepackage[margin=0.7in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\begin{document}\n\\section*{" + esc(title) +
                    "}\n" + paragraphs + "\n\\end{document}\n", encoding="utf-8")


def make_cover_letter(job, requirements: dict, resume_text: str, tone: str = "professional") -> tuple[str, dict]:
    if tone not in {"professional", "technical", "concise", "formal"}:
        raise ValueError("Unsupported writing tone")
    all_skills = requirements.get("required_skills", []) + requirements.get("preferred_skills", [])
    evidenced = [skill for skill in all_skills if any(_contains(resume_text, alias)
                for alias in SKILLS.get(skill, [skill]))]
    if tone == "concise":
        opening = f"I am applying for the {job.title} position at {job.company}."
    else:
        opening = f"I am writing to apply for the {job.title} position at {job.company}."
    paragraphs = [opening]
    if evidenced:
        cited = ", ".join(evidenced[:6])
        paragraphs.append(f"The job description mentions {cited}. Those terms also appear in my resume, which is included for your review.")
    else:
        paragraphs.append("I have included my resume for your review. Please consider the experience and skills described there against the requirements for this role.")
    if tone == "concise":
        paragraphs.append("Thank you for considering my application.")
        paragraphs.append("Regards,")
    elif tone == "formal":
        paragraphs.append("Thank you for your time and consideration. I would welcome the opportunity to discuss my application.")
        paragraphs.append("Yours sincerely,")
    elif tone == "technical":
        paragraphs.append("I would welcome the opportunity to discuss how the experience described in my resume relates to this role.")
        paragraphs.append("Regards,")
    else:
        paragraphs.append("Thank you for your time and consideration. I would welcome the opportunity to discuss my application.")
        paragraphs.append("Regards,")
    provenance = {"job_id": str(job.id),
                  "resume_evidence_terms": evidenced, "tone": tone,
                  "claims_limited_to_resume_text": True}
    return "\n\n".join(paragraphs), provenance


def draft_answer(question: str, job, requirements: dict, resume_text: str,
                 preferences: dict | None = None) -> tuple[str, dict, bool]:
    q = question.casefold()
    evidence = [skill for skill in requirements.get("required_skills", []) + requirements.get("preferred_skills", [])
                if any(_contains(resume_text, alias) for alias in SKILLS.get(skill, [skill]))]
    if any(term in q for term in ("salary", "compensation", "pay expectation")):
        answer = str((preferences or {}).get("salary_expectation", (preferences or {}).get("expected_salary", "")))
        return answer, {"source": "candidate preference" if answer else None}, not bool(answer)
    if any(term in q for term in ("notice period", "when can you start", "availability to start")):
        answer = str((preferences or {}).get("notice_period", ""))
        return answer, {"source": "candidate preference" if answer else None}, not bool(answer)
    if "join" in q or "company" in q or "interested" in q or "why do you want" in q or "why this role" in q:
        skill_clause = f" The role mentions {', '.join(requirements.get('required_skills', [])[:5])}." if requirements.get("required_skills") else ""
        return (f"I am interested in the {job.title} position at {job.company}.{skill_clause}",
                {"source": "job title, company, and extracted job description"}, False)
    if any(term in q for term in ("suitable", "qualified", "fit for", "your strengths", "relevant skills")):
        if evidence:
            return (f"My resume includes references to {', '.join(evidence[:6])}, which are also listed in the job description.",
                    {"source": "literal overlap between resume text and job description", "evidence_terms": evidence[:6]}, False)
        return "", {"source": None}, True
    return "", {"source": None}, True
