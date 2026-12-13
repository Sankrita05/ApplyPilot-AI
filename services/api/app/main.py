import hashlib
import uuid
from pathlib import Path

import fitz
from docx import Document
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import settings
from app.db import get_db
from app.intelligence import calculate_match, extract_job_requirements
from app.job_schemas import CandidateSkillsPatch, JobImport
from app.models import CandidateProfile, Job, JobMatchScore, Resume, User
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
def list_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    jobs = db.scalars(select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc())).all()
    results = []
    for job in jobs:
        match = db.scalar(select(JobMatchScore).where(JobMatchScore.user_id == user.id, JobMatchScore.job_id == job.id))
        results.append({**_job_out(job), "match": match.result if match else None})
    return {"items": results, "next_cursor": None}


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
