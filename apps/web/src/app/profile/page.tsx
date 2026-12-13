"use client";

import { FormEvent, useEffect, useState } from "react";
import { request, token } from "@/lib/api";

type Profile = {
  full_name?: string; email: string; phone?: string; location?: string; skills?: string[];
  verified_fields?: Record<string, boolean>; preferences?: Record<string, string>; profile_version?: number;
};
type Resume = { id: string; filename: string; verified: boolean; parsed_characters: number };

export default function ProfilePage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [verified, setVerified] = useState<Record<string, boolean>>({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const [candidate, resumeData] = await Promise.all([request("/profile"), request("/resumes")]);
    setProfile(candidate); setResumes(resumeData.items); setVerified(candidate.verified_fields ?? {});
  }

  useEffect(() => {
    if (!token()) { window.location.href = "/login"; return; }
    load().catch(e => setError(e.message));
  }, []);

  function edited(field: string) {
    setVerified(current => ({ ...current, [field]: false }));
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return;
    const form = new FormData(event.currentTarget);
    const skills = String(form.get("skills") ?? "").split(",").map(s => s.trim()).filter(Boolean);
    const preferences = { ...(profile.preferences ?? {}),
      expected_salary: String(form.get("expected_salary") ?? "").trim(),
      notice_period: String(form.get("notice_period") ?? "").trim() };
    try {
      const updated = await request("/profile", { method: "PATCH", body: JSON.stringify({
        full_name: form.get("full_name"), phone: form.get("phone"), location: form.get("location"),
        skills, preferences, verified_fields: verified,
      }) });
      setProfile(updated); setVerified(updated.verified_fields ?? {});
      setMessage("Profile saved. Only checked facts are eligible for form filling."); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not save"); }
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("file");
    if (!(file instanceof File)) return;
    const body = new FormData(); body.append("file", file);
    try {
      await request("/resumes", { method: "POST", body }); await load(); form.reset();
      setMessage("Resume uploaded and text extracted. Review its details before using them."); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Upload failed"); }
  }

  const verifyCheckbox = (field: string, label: string) => <label className="verify-check">
    <input type="checkbox" checked={!!verified[field]} onChange={event => setVerified(current => ({ ...current, [field]: event.target.checked }))} />
    I verified {label}
  </label>;

  return <main className="main">
    <p className="eyebrow">Profile &amp; preferences</p>
    <h1>Your candidate profile</h1>
    <p className="muted">Review your details and mark facts you have checked. Automation uses only checked fields.</p>
    {error && <p role="alert" className="alert">{error}</p>}
    {message && <p className="success">{message}</p>}
    {profile && <>
      <section className="card">
        <h2 className="section-title">Contact, skills and preferences</h2>
        <form onSubmit={save} className="form-grid">
          <div className="verify-field"><label>Full name<input name="full_name" defaultValue={profile.full_name ?? ""} onChange={() => edited("full_name")} /></label>{verifyCheckbox("full_name", "your full name")}</div>
          <div className="verify-field"><label>Email<input value={profile.email} disabled /></label>{verifyCheckbox("email", "your email address")}</div>
          <div className="verify-field"><label>Phone<input name="phone" defaultValue={profile.phone ?? ""} onChange={() => edited("phone")} /></label>{verifyCheckbox("phone", "your phone number")}</div>
          <div className="verify-field"><label>Location<input name="location" defaultValue={profile.location ?? ""} onChange={() => edited("location")} /></label>{verifyCheckbox("location", "your location")}</div>
          <div className="verify-field wide"><label>Skills, comma separated<input name="skills" defaultValue={(profile.skills ?? []).join(", ")} placeholder="Python, FastAPI, SQL" onChange={() => edited("skills")} /></label>{verifyCheckbox("skills", "your listed skills")}</div>
          <label>Salary expectation<input name="expected_salary" defaultValue={profile.preferences?.expected_salary ?? ""} placeholder="Enter your own response" /></label>
          <label>Notice period<input name="notice_period" defaultValue={profile.preferences?.notice_period ?? ""} placeholder="Enter your own response" /></label>
          <div className="wide"><button className="button">Save profile</button></div>
        </form>
      </section>
      <section className="card" style={{ marginTop: 18 }}>
        <h2 className="section-title">Resume library</h2>
        <form onSubmit={upload} className="upload-row"><input type="file" name="file" accept=".pdf,.docx,.txt" required /><button className="button secondary">Upload resume</button></form>
        {resumes.length ? <ul className="resume-list">{resumes.map(resume => <li key={resume.id}><strong>{resume.filename}</strong><span className="muted">{resume.parsed_characters.toLocaleString()} text characters · {resume.verified ? "verified" : "not verified"}</span></li>)}</ul> : <p className="muted">No resumes uploaded yet.</p>}
      </section>
    </>}
  </main>;
}
