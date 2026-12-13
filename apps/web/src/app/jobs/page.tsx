"use client";

import { FormEvent, useEffect, useState } from "react";
import { API, request, token } from "@/lib/api";

type Job = {
  id: string; title: string; company: string; location?: string; url?: string;
  requirements: { required_skills: string[]; preferred_skills: string[] };
  match?: { score: number | null; score_confidence: number; explanation: string } | null;
};
type Resume = { id: string; filename: string };
type Source = { id: string; provider: string; display_name: string; region: string; last_sync_at?: string | null; last_error_code?: string | null };
type Generated = { tailored_resume_id: string; cover_letter_id: string; downloads: Record<string, string>; comparison: { tailored_sections: string[]; missing_job_keywords: string[] }; cover_letter: { content: string } };
type AnswerDraft = { id: string; question: string; answer: string; needs_candidate_input: boolean; verified_by_user: boolean };
type Prepared = { application_id: string; status: string; task_state: string; preview: { title: string; final_url: string; fields: Array<{ label: string; mapped_to: string | null; filled: boolean; required: boolean; candidate_value?: string | null }>; warnings: string[]; required_missing: string[] }; screenshot_url?: string | null };

export default function JobsPage() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [sources, setSources] = useState<Source[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [generated, setGenerated] = useState<Record<string, Generated>>({});
  const [answers, setAnswers] = useState<Record<string, AnswerDraft[]>>({});
  const [prepared, setPrepared] = useState<Record<string, Prepared>>({});
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function load() {
    const [jobData, resumeData, sourceData] = await Promise.all([
      request("/jobs"), request("/resumes"), request("/job-sources"),
    ]);
    setJobs(jobData.items);
    setResumes(resumeData.items);
    setSources(sourceData.items);
    if (!resumeId && resumeData.items.length) setResumeId(resumeData.items[0].id);
  }

  useEffect(() => {
    if (!token()) { window.location.href = "/login"; return; }
    load().catch(e => setError(e.message));
  }, []);

  async function importJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await request("/jobs/import", { method: "POST", body: JSON.stringify({
        title: data.get("title"), company: data.get("company"),
        location: data.get("location") || null, url: data.get("url") || null,
        description: data.get("description"),
      }) });
      await load(); form.reset(); setError(""); setMessage("Job imported and requirements extracted.");
    } catch (e) { setError(e instanceof Error ? e.message : "Import failed"); }
  }

  async function filterJobs(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const params = new URLSearchParams();
    const q = String(values.get("q") ?? "").trim();
    const location = String(values.get("location") ?? "").trim();
    if (q) params.set("q", q);
    if (location) params.set("location", location);
    try {
      const query = params.toString();
      const result = await request(`/jobs${query ? `?${query}` : ""}`);
      setJobs(result.items); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not filter jobs"); }
  }

  async function addSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await request("/job-sources", { method: "POST", body: JSON.stringify({
        provider: data.get("provider"), board_token: data.get("board_token"),
        display_name: data.get("display_name"), region: data.get("region"),
      }) });
      await load(); form.reset(); setError(""); setMessage("Company job board connected.");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not add source"); }
  }

  async function syncSource(id: string) {
    try {
      const result = await request(`/job-sources/${id}/sync`, { method: "POST" });
      await load(); setError("");
      setMessage(`Sync complete: ${result.created} new, ${result.updated} updated, ${result.duplicates} duplicates skipped, ${result.closed} no longer open.`);
    } catch (e) { setError(e instanceof Error ? e.message : "Board sync failed"); }
  }

  async function calculateMatch(id: string) {
    try {
      const result = await request(`/jobs/${id}/match`, { method: "POST" });
      setJobs(current => current.map(job => job.id === id ? { ...job, match: result } : job));
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Match failed"); }
  }

  async function generateDocuments(id: string) {
    if (!resumeId) { setError("Upload a resume in your profile before generating documents."); return; }
    try {
      const result = await request(`/jobs/${id}/documents`, { method: "POST", body: JSON.stringify({ resume_id: resumeId, tone: "professional" }) });
      setGenerated(current => ({ ...current, [id]: result })); setError("");
      setMessage("Job-linked resume and cover letter drafts are ready for review.");
    } catch (e) { setError(e instanceof Error ? e.message : "Document generation failed"); }
  }

  async function draftAnswers(id: string) {
    try {
      const result = await request(`/jobs/${id}/answers`, { method: "POST", body: JSON.stringify({}) });
      setAnswers(current => ({ ...current, [id]: result.items })); setError("");
      setMessage("Answer drafts are ready. Review each answer and verify it before use.");
    } catch (e) { setError(e instanceof Error ? e.message : "Answer generation failed"); }
  }

  async function prepareApplication(job: Job) {
    try {
      let docs = generated[job.id];
      if (!docs) {
        if (!resumeId) { setError("Upload a resume and generate job-linked documents first."); return; }
        docs = await request(`/jobs/${job.id}/documents`, { method: "POST", body: JSON.stringify({ resume_id: resumeId, tone: "professional" }) });
        setGenerated(current => ({ ...current, [job.id]: docs! }));
      }
      const existing = await request("/applications");
      let application = existing.items.find((item: { job_id: string }) => item.job_id === job.id);
      if (!application) application = await request("/applications", { method: "POST", body: JSON.stringify({ job_id: job.id, mode: "prepare" }) });
      const result = await request(`/applications/${application.id}/prepare`, { method: "POST", body: JSON.stringify({ tailored_resume_id: docs.tailored_resume_id, cover_letter_id: docs.cover_letter_id }) });
      setPrepared(current => ({ ...current, [job.id]: result }));
      setMessage(result.status === "application_prepared" ? "Form prepared for review. Nothing was submitted." : "Automation paused for human assistance. Nothing was submitted.");
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Application preparation failed"); }
  }

  function editAnswer(jobId: string, answerId: string, answer: string) {
    setAnswers(current => ({ ...current, [jobId]: (current[jobId] ?? []).map(item =>
      item.id === answerId ? { ...item, answer, verified_by_user: false } : item) }));
  }

  async function verifyAnswer(jobId: string, item: AnswerDraft) {
    try {
      const result = await request(`/answers/${item.id}`, { method: "PATCH", body: JSON.stringify({ answer: item.answer, verified: true }) });
      setAnswers(current => ({ ...current, [jobId]: (current[jobId] ?? []).map(answer =>
        answer.id === item.id ? { ...answer, verified_by_user: result.verified_by_user, needs_candidate_input: result.needs_candidate_input } : answer) }));
      setMessage("Answer saved and marked as verified by you."); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not verify answer"); }
  }

  const apiOrigin = API.replace(/\/api\/v1\/?$/, "");
  return <main className="main">
    <div className="eyebrow">Discover jobs</div>
    <h1>Bring opportunities into your workspace.</h1>
    <p className="muted">Connect a company&apos;s published Greenhouse or Lever board, or import a job manually.</p>
    {error && <p role="alert" className="alert">{error}</p>}
    {message && <p className="success">{message}</p>}

    <section className="card">
      <h2 className="section-title">Connect a company board</h2>
      <form onSubmit={addSource} className="form-grid">
        <label>Provider<select name="provider"><option value="greenhouse">Greenhouse</option><option value="lever">Lever</option></select></label>
        <label>Board or site token<input name="board_token" required minLength={2} placeholder="company-slug" /></label>
        <label>Company display name<input name="display_name" required /></label>
        <label>Lever region<select name="region"><option value="global">Global</option><option value="eu">EU</option></select></label>
        <div className="wide"><button className="button">Connect board</button></div>
      </form>
      {sources.length > 0 && <ul className="source-list">{sources.map(source => <li key={source.id}>
        <div><strong>{source.display_name}</strong><span className="muted"> · {source.provider} · {source.last_sync_at ? `Last sync attempt ${new Date(source.last_sync_at).toLocaleString()}` : "Not synced"}{source.last_error_code ? ` · Error: ${source.last_error_code}` : ""}</span></div>
        <button className="button secondary" onClick={() => syncSource(source.id)}>Sync jobs</button>
      </li>)}</ul>}
    </section>

    <section className="card" style={{ marginTop: 16 }}>
      <h2 className="section-title">Import a job manually</h2>
      <form onSubmit={importJob} className="form-grid">
        <label>Job title<input name="title" required minLength={2} /></label>
        <label>Company<input name="company" required /></label>
        <label>Location<input name="location" /></label>
        <label>Application URL<input name="url" type="url" placeholder="https://" /></label>
        <label className="wide">Job description<textarea name="description" required minLength={30} rows={7} /></label>
        <div className="wide"><button className="button">Import job</button></div>
      </form>
    </section>

    <section style={{ marginTop: 28 }}>
      <h2 className="section-title">Your jobs <span className="muted">({jobs.length})</span></h2>
      <form onSubmit={filterJobs} className="filter-row"><input name="q" placeholder="Filter by title, company, or description" aria-label="Search imported jobs" /><input name="location" placeholder="Location" aria-label="Filter by location" /><button className="button secondary">Filter</button></form>
      {jobs.length === 0 && <div className="empty">Your imported jobs will appear here.</div>}
      {jobs.map(job => <article className="card job-card" key={job.id}>
        <div className="job-header"><div><h3>{job.title}</h3><p className="muted">{job.company}{job.location ? ` · ${job.location}` : ""}</p></div>
          {job.match?.score != null && <span className="score">{job.match.score}<small>/100</small></span>}
        </div>
        <p className="muted">Required skills: {job.requirements.required_skills.join(", ") || "None extracted"}{job.requirements.preferred_skills.length ? ` · Preferred: ${job.requirements.preferred_skills.join(", ")}` : ""}</p>
        {job.match && <p className="match-explain">{job.match.explanation} Confidence {Math.round(job.match.score_confidence * 100)}%.</p>}
        <div className="action-row">
          <button className="button secondary" onClick={() => calculateMatch(job.id)}>Calculate match</button>
          {resumes.length > 0 && <select value={resumeId} onChange={e => setResumeId(e.target.value)} aria-label="Resume to tailor">{resumes.map(resume => <option key={resume.id} value={resume.id}>{resume.filename}</option>)}</select>}
          <button className="button" onClick={() => generateDocuments(job.id)}>Generate documents</button>
          <button className="button secondary" onClick={() => draftAnswers(job.id)}>Draft application answers</button>
          {job.url && <button className="button" onClick={() => prepareApplication(job)}>Prepare form</button>}
          {job.url && <a className="inline-link" href={job.url} target="_blank" rel="noreferrer">Open application page</a>}
        </div>
        {generated[job.id] && <div className="generated"><strong>Review generated drafts</strong>
          <div className="download-row">{Object.entries(generated[job.id].downloads).map(([format, path]) => <a key={format} href={`${apiOrigin}${path}`} target="_blank" rel="noreferrer">Download {format.toUpperCase()}</a>)}</div>
          <p className="muted">Sections reordered: {generated[job.id].comparison.tailored_sections.join(" → ") || "No headings detected"}. Resume wording was preserved. Missing keywords: {generated[job.id].comparison.missing_job_keywords.join(", ") || "None detected"}</p>
          <details><summary>Cover letter draft</summary><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.7 }}>{generated[job.id].cover_letter.content}</p></details>
        </div>}
        {answers[job.id] && <div className="generated"><strong>Application answer drafts</strong>{answers[job.id].map(item => <div className="answer-draft" key={item.id}>
          <label>{item.question}<textarea value={item.answer} onChange={e => editAnswer(job.id, item.id, e.target.value)} rows={3} placeholder={item.needs_candidate_input ? "Add your own answer before verification" : "Review and edit this draft"} /></label>
          <div className="answer-actions"><span className={item.verified_by_user ? "verified-label" : "muted"}>{item.verified_by_user ? "Verified by you" : item.needs_candidate_input ? "Candidate input needed" : "Review required"}</span>
            <button className="button secondary" onClick={() => verifyAnswer(job.id, item)} disabled={!item.answer.trim()}>Save &amp; verify</button></div>
        </div>)}</div>}
        {prepared[job.id] && <div className="generated"><strong>Application form preview — stopped before submission</strong><p className="muted">{prepared[job.id].preview.title} · {prepared[job.id].task_state}</p>{prepared[job.id].screenshot_url && <a className="inline-link" href={`${apiOrigin}${prepared[job.id].screenshot_url}`} target="_blank" rel="noreferrer">View completed-form screenshot</a>}{prepared[job.id].preview.warnings.map(warning => <p className="alert" key={warning}>{warning}</p>)}<ul className="mapped-fields">{prepared[job.id].preview.fields.map((field, index) => <li key={`${field.label}-${index}`}><span>{field.label || "Unnamed field"}</span><span className="muted">{field.filled ? `Filled ${field.mapped_to}: ${field.candidate_value ?? "document attached"}` : field.required ? "Required; human input needed" : "Left blank"}</span></li>)}</ul></div>}
      </article>)}
    </section>
  </main>;
}
