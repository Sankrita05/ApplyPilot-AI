import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf as fitz
from docx import Document
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core import settings
from app.db import get_db
from app.intelligence import calculate_match, extract_job_requirements
from app.generation import draft_answer, make_cover_letter, tailor_text, write_docx, write_latex, write_pdf
from app.job_schemas import AnswerEdit, CandidateSkillsPatch, GenerateAnswers, GenerateDocuments, JobImport, JobSourceCreate
from app.job_sources import ADAPTERS, JobSourceError
from app.models import ApplicationAnswer, CandidateProfile, CoverLetter, Job, JobMatchScore, JobSource, Resume, TailoredResume, User
from app.schemas import Credentials, ProfileOut, ProfilePatch, TokenOut, UserOut
from app.security import current_user, encode_token, password_hash

app = FastAPI(title="ApplyPilot AI API", version="0.1.0", description="Job research and application preparation API")
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/auth/register", response_model=UserOut, status_code=201)
def register(payload: Credentials, db: Session = Depends(get_db)):
    email = str(payload.email).lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(email=email, password_hash=password_hash.hash(payload.password))
    user.profile = CandidateProfile(email=email)
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserOut(id=str(user.id), email=user.email)


@app.post("/api/v1/auth/login", response_model=TokenOut)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == form.username.lower()))
    # Use the same response for unknown accounts and wrong passwords.
    if not user or not password_hash.verify(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password", headers={"WWW-Authenticate": "Bearer"})
    return TokenOut(access_token=encode_token(user.id))


@app.get("/api/v1/profile", response_model=ProfileOut)
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    if not profile:
        profile = CandidateProfile(user_id=user.id, email=user.email)
        db.add(profile)
        db.commit()
    return ProfileOut(full_name=profile.full_name, email=profile.email or user.email, phone=profile.phone,
                      location=profile.location, verified_fields=profile.verified_fields,
                      preferences=profile.preferences, skills=profile.skills, profile_version=profile.profile_version)


@app.patch("/api/v1/profile", response_model=ProfileOut)
def patch_profile(payload: ProfilePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    if not profile:
        profile = CandidateProfile(user_id=user.id, email=user.email)
        db.add(profile)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(profile, key, value)
    profile.profile_version += 1
    db.commit()
    return get_profile(user, db)


@app.post("/api/v1/resumes", status_code=201)
async def upload_resume(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    allowed = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain"}
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(status_code=415, detail="Upload a PDF, DOCX, or TXT resume")
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Resume exceeds the upload size limit")
    # Validate document signature/content before persisting.
    try:
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError("invalid PDF signature")
            text = "\n".join(page.get_text() for page in fitz.open(stream=data, filetype="pdf"))
        elif suffix == ".docx":
            document = Document(__import__("io").BytesIO(data))
            text = "\n".join(p.text for p in document.paragraphs)
        else:
            text = data.decode("utf-8-sig")
    except Exception:
        raise HTTPException(status_code=400, detail="The uploaded document could not be read")
    checksum = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Resume).where(Resume.user_id == user.id, Resume.checksum == checksum))
    if existing:
        return {"id": str(existing.id), "filename": existing.filename, "duplicate": True}
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    key = f"{user.id}/{uuid.uuid4()}{suffix}"
    path = settings.upload_dir / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    resume = Resume(user_id=user.id, filename=Path(file.filename or "resume").name,
                    storage_key=key, media_type=allowed[suffix], checksum=checksum, parsed_text=text)
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return {"id": str(resume.id), "filename": resume.filename, "parsed_characters": len(text), "verified": False}


@app.get("/api/v1/resumes")
def list_resumes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())).all()
    return {"items": [{"id": str(r.id), "filename": r.filename, "created_at": r.created_at,
                        "verified": r.verified, "parsed_characters": len(r.parsed_text or "")} for r in rows], "next_cursor": None}


def _job_out(job: Job):
    return {"id": str(job.id), "title": job.title, "company": job.company, "location": job.location,
            "url": job.url, "description": job.description, "requirements": job.requirements,
            "source_type": job.source_type, "workplace_type": job.workplace_type,
            "employment_type": job.employment_type,
            "posted_at": job.posted_at.isoformat() if job.posted_at else None,
            "is_open": job.is_open,
            "last_seen_at": job.last_seen_at.isoformat() if job.last_seen_at else None,
            "created_at": job.created_at.isoformat()}


@app.post("/api/v1/jobs/import", status_code=201)
def import_job(payload: JobImport, user: User = Depends(current_user), db: Session = Depends(get_db)):
    normalized = "|".join([payload.company.strip().casefold(), payload.title.strip().casefold(),
                           (payload.location or "").strip().casefold()])
    fingerprint = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    existing = db.scalar(select(Job).where(Job.user_id == user.id, Job.fingerprint == fingerprint))
    if existing:
        return {**_job_out(existing), "duplicate": True}
    requirements = extract_job_requirements(payload.description)
    job = Job(user_id=user.id, title=payload.title.strip(), company=payload.company.strip(),
              location=payload.location.strip() if payload.location else None,
              url=str(payload.url) if payload.url else None, description=payload.description,
              fingerprint=fingerprint, requirements=requirements, source_type="manual")
    db.add(job)
    db.commit()
    db.refresh(job)
    return {**_job_out(job), "duplicate": False}


@app.get("/api/v1/jobs")
def list_jobs(q: str | None = Query(default=None, max_length=200),
              location: str | None = Query(default=None, max_length=200),
              include_closed: bool = False,
              limit: int = Query(default=100, ge=1, le=200),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    statement = select(Job).where(Job.user_id == user.id)
    if not include_closed:
        statement = statement.where(Job.is_open.is_(True))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        statement = statement.where(or_(Job.title.ilike(pattern), Job.company.ilike(pattern), Job.description.ilike(pattern)))
    if location and location.strip():
        statement = statement.where(Job.location.ilike(f"%{location.strip()}%"))
    jobs = db.scalars(statement.order_by(Job.created_at.desc()).limit(limit)).all()
    results = []
    for job in jobs:
        match = db.scalar(select(JobMatchScore).where(JobMatchScore.user_id == user.id, JobMatchScore.job_id == job.id))
        results.append({**_job_out(job), "match": match.result if match else None})
    return {"items": results, "next_cursor": None}


@app.post("/api/v1/job-sources", status_code=201)
def create_job_source(payload: JobSourceCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    existing = db.scalar(select(JobSource).where(JobSource.user_id == user.id,
        JobSource.provider == payload.provider, JobSource.board_token == payload.board_token))
    if existing:
        raise HTTPException(status_code=409, detail="This board is already connected to your account")
    source = JobSource(user_id=user.id, provider=payload.provider, board_token=payload.board_token,
                       display_name=payload.display_name.strip(), region=payload.region)
    db.add(source)
    db.commit()
    db.refresh(source)
    return {"id": str(source.id), "provider": source.provider, "display_name": source.display_name,
            "region": source.region, "enabled": source.enabled, "last_sync_at": None}


@app.get("/api/v1/job-sources")
def list_job_sources(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(JobSource).where(JobSource.user_id == user.id).order_by(JobSource.created_at.desc())).all()
    return {"items": [{"id": str(row.id), "provider": row.provider, "display_name": row.display_name,
        "region": row.region, "enabled": row.enabled,
        "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
        "last_error_code": row.last_error_code} for row in rows]}


@app.post("/api/v1/job-sources/{source_id}/sync")
async def sync_job_source(source_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    source = db.scalar(select(JobSource).where(JobSource.id == source_id, JobSource.user_id == user.id))
    if not source:
        raise HTTPException(status_code=404, detail="Job source not found")
    if not source.enabled:
        raise HTTPException(status_code=409, detail="Job source is disabled")
    if source.last_sync_at and datetime.now(timezone.utc) - source.last_sync_at < timedelta(seconds=30):
        raise HTTPException(status_code=429, detail="Wait 30 seconds before synchronizing this board again")
    adapter = ADAPTERS.get(source.provider)
    if adapter is None:
        raise HTTPException(status_code=400, detail="Unsupported job source provider")
    try:
        listings = await adapter.fetch(source)
    except JobSourceError as exc:
        source.last_error_code = exc.code
        source.last_sync_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=exc.status_code, detail="The job board could not be synchronized; try again later")
    now = datetime.now(timezone.utc)
    source_jobs = db.scalars(select(Job).where(Job.user_id == user.id, Job.source_id == source.id)).all()
    closed = sum(1 for row in source_jobs if row.is_open)
    for row in source_jobs:
        row.is_open = False
    created, updated, duplicates = 0, 0, 0
    for listing in listings:
        normalized = "|".join([listing.company.strip().casefold(), listing.title.strip().casefold(),
                               (listing.location or "").strip().casefold()])
        fingerprint = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        job = db.scalar(select(Job).where(Job.source_id == source.id, Job.external_id == listing.external_id))
        if job is None:
            job = db.scalar(select(Job).where(Job.user_id == user.id, Job.fingerprint == fingerprint,
                                              Job.external_id.is_(None), Job.source_id.is_(None)))
            if job:
                duplicates += 1
        else:
            updated += 1
        description = listing.description[:50000]
        if job is None:
            job = Job(user_id=user.id, source_id=source.id, external_id=listing.external_id,
                title=listing.title[:250], company=listing.company[:250], location=(listing.location or "")[:250] or None,
                url=listing.url, description=description, fingerprint=fingerprint,
                requirements=extract_job_requirements(description), source_type=source.provider,
                workplace_type=listing.workplace_type, employment_type=listing.employment_type,
                posted_at=listing.posted_at, is_open=True, last_seen_at=now)
            db.add(job)
            created += 1
        else:
            job.title, job.company = listing.title[:250], listing.company[:250]
            job.location, job.url, job.description = (listing.location or "")[:250] or None, listing.url, description
            job.requirements = extract_job_requirements(description)
            job.workplace_type, job.employment_type, job.posted_at = listing.workplace_type, listing.employment_type, listing.posted_at
            job.is_open, job.last_seen_at = True, now
            if job.source_id is None:
                job.source_id, job.external_id, job.source_type = source.id, listing.external_id, source.provider
            if job.fingerprint != fingerprint and not db.scalar(select(Job.id).where(
                    Job.user_id == user.id, Job.fingerprint == fingerprint, Job.id != job.id)):
                job.fingerprint = fingerprint
    source.last_sync_at = now
    source.last_error_code = None
    db.commit()
    return {"source_id": str(source.id), "provider": source.provider, "fetched": len(listings),
            "created": created, "updated": updated, "duplicates": duplicates, "closed": closed,
            "synced_at": source.last_sync_at.isoformat()}


@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_out(job)


@app.patch("/api/v1/profile/skills")
def set_candidate_skills(payload: CandidateSkillsPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    skills = payload.skills
    if any(not isinstance(s, str) or len(s) > 100 for s in skills):
        raise HTTPException(status_code=422, detail="Each skill must be at most 100 characters")
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    if not profile:
        profile = CandidateProfile(user_id=user.id, email=user.email)
        db.add(profile)
    profile.skills = sorted({s.strip() for s in skills if s.strip()})
    profile.profile_version += 1
    db.commit()
    return {"skills": profile.skills, "profile_version": profile.profile_version,
            "note": "User-provided skills; review them for accuracy before relying on a match."}


@app.post("/api/v1/jobs/{job_id}/match")
def match_job(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    resumes = db.scalars(select(Resume).where(Resume.user_id == user.id)).all()
    resume_text = "\n".join(r.parsed_text or "" for r in resumes)
    result = calculate_match(job.requirements, resume_text, profile.skills if profile else [])
    record = db.scalar(select(JobMatchScore).where(JobMatchScore.user_id == user.id, JobMatchScore.job_id == job.id))
    if not record:
        record = JobMatchScore(user_id=user.id, job_id=job.id)
        db.add(record)
    record.score = result["score"]
    record.result = result
    db.commit()
    return result


@app.post("/api/v1/jobs/{job_id}/documents", status_code=201)
def generate_documents(job_id: uuid.UUID, payload: GenerateDocuments,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    resume = db.scalar(select(Resume).where(Resume.id == payload.resume_id, Resume.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not resume or not resume.parsed_text:
        raise HTTPException(status_code=404, detail="Resume not found or contains no extractable text")
    tailored_text, comparison = tailor_text(resume.parsed_text, job.requirements)
    tailored_id = uuid.uuid4()
    relative = Path(str(user.id)) / str(tailored_id)
    directory = settings.upload_dir / relative
    directory.mkdir(parents=True, exist_ok=True)
    docx_key, pdf_key, tex_key = relative / "resume.docx", relative / "resume.pdf", relative / "resume.tex"
    title = f"Resume for {job.title} at {job.company}"
    write_docx(settings.upload_dir / docx_key, title, tailored_text)
    write_pdf(settings.upload_dir / pdf_key, title, tailored_text)
    write_latex(settings.upload_dir / tex_key, title, tailored_text)
    tailored = TailoredResume(id=tailored_id, user_id=user.id, job_id=job.id, source_resume_id=resume.id,
        docx_key=str(docx_key), pdf_key=str(pdf_key), latex_key=str(tex_key), comparison=comparison,
        content_hash=comparison["tailored_sha256"])
    letter_text, provenance = make_cover_letter(job, job.requirements, resume.parsed_text, payload.tone)
    provenance["source_resume_id"] = str(resume.id)
    letter = CoverLetter(user_id=user.id, job_id=job.id, source_resume_id=resume.id,
                         content=letter_text, tone=payload.tone, provenance=provenance)
    db.add_all([tailored, letter])
    db.commit()
    db.refresh(letter)
    return {"tailored_resume_id": str(tailored.id), "cover_letter_id": str(letter.id),
            "job_id": str(job.id), "source_resume_id": str(resume.id),
            "downloads": {"docx": f"/api/v1/documents/resumes/{tailored.id}/docx",
                          "pdf": f"/api/v1/documents/resumes/{tailored.id}/pdf",
                          "latex": f"/api/v1/documents/resumes/{tailored.id}/latex"},
            "comparison": comparison, "cover_letter": {"id": str(letter.id), "content": letter.content,
                                "tone": letter.tone, "provenance": letter.provenance}}


@app.get("/api/v1/documents/resumes/{document_id}/{format}")
def download_tailored_resume(document_id: uuid.UUID, format: str,
                             user: User = Depends(current_user), db: Session = Depends(get_db)):
    keys = {"docx": ("docx_key", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "pdf": ("pdf_key", "application/pdf"), "latex": ("latex_key", "application/x-tex")}
    if format not in keys:
        raise HTTPException(status_code=404, detail="Unsupported document format")
    record = db.scalar(select(TailoredResume).where(TailoredResume.id == document_id,
                                                    TailoredResume.user_id == user.id))
    if not record:
        raise HTTPException(status_code=404, detail="Document not found")
    key, media = keys[format]
    path = settings.upload_dir / getattr(record, key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Document file not found")
    return FileResponse(path, media_type=media, filename=f"applypilot-resume.{ 'tex' if format == 'latex' else format }")


@app.get("/api/v1/jobs/{job_id}/documents")
def list_generated_documents(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    resumes = db.scalars(select(TailoredResume).where(TailoredResume.job_id == job.id,
                                                      TailoredResume.user_id == user.id).order_by(TailoredResume.created_at.desc())).all()
    letters = db.scalars(select(CoverLetter).where(CoverLetter.job_id == job.id,
                                                   CoverLetter.user_id == user.id).order_by(CoverLetter.created_at.desc())).all()
    return {"tailored_resumes": [{"id": str(r.id), "source_resume_id": str(r.source_resume_id),
            "comparison": r.comparison, "created_at": r.created_at.isoformat()} for r in resumes],
            "cover_letters": [{"id": str(c.id), "source_resume_id": str(c.source_resume_id),
            "content": c.content, "tone": c.tone, "provenance": c.provenance,
            "created_at": c.created_at.isoformat()} for c in letters]}


@app.post("/api/v1/jobs/{job_id}/answers", status_code=201)
def generate_answers(job_id: uuid.UUID, payload: GenerateAnswers,
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    resumes = db.scalars(select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())).all()
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    source_resume = resumes[0] if resumes else None
    resume_text = source_resume.parsed_text or "" if source_resume else ""
    results = []
    for question in payload.questions:
        answer, facts, needs_input = draft_answer(question, job, job.requirements,
                                                  resume_text, profile.preferences if profile else {})
        item = ApplicationAnswer(user_id=user.id, job_id=job.id, question=question, answer=answer,
                                 source_facts=facts, needs_candidate_input=needs_input)
        if source_resume and facts.get("source"):
            facts["source_resume_id"] = str(source_resume.id)
        db.add(item)
        db.flush()
        results.append({"id": str(item.id), "question": question, "answer": answer,
                        "needs_candidate_input": needs_input, "source_facts": item.source_facts,
                        "verified_by_user": False})
    db.commit()
    return {"items": results}


@app.patch("/api/v1/answers/{answer_id}")
def edit_application_answer(answer_id: uuid.UUID, payload: AnswerEdit,
                            user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(ApplicationAnswer).where(ApplicationAnswer.id == answer_id,
                                                     ApplicationAnswer.user_id == user.id))
    if not item:
        raise HTTPException(status_code=404, detail="Answer draft not found")
    if payload.verified and not payload.answer.strip():
        raise HTTPException(status_code=422, detail="A blank answer cannot be marked verified")
    item.answer = payload.answer
    item.needs_candidate_input = not payload.verified and not bool(payload.answer.strip())
    item.verified_by_user_at = datetime.now(timezone.utc) if payload.verified else None
    db.commit()
    return {"id": str(item.id), "question": item.question, "answer": item.answer,
            "verified_by_user": item.verified_by_user_at is not None,
            "needs_candidate_input": item.needs_candidate_input}
