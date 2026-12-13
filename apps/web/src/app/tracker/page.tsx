"use client";

import { useEffect, useState } from "react";
import { API, request, token } from "@/lib/api";

type Application = { id: string; job_id: string; company: string; title: string; status: string; updated_at: string; submitted_at?: string | null; submission_evidence?: { source?: string; details?: string } };
type Preview = { id: string; status: string; preview_hash: string; job: { title: string; company: string; url: string }; package: { documents: { resume?: { id: string; download_path: string } | null; cover_letter?: { content: string; uploaded_to_application: boolean } | null }; form: { fields?: Array<{ label: string; filled: boolean; mapped_to?: string | null; candidate_value?: string | null; required?: boolean }>; warnings?: string[]; required_missing?: string[] }; submission_performed: boolean }; tasks: Array<{ screenshot_available: boolean }> };
type Notification = { id: string; title: string; message: string; read_at?: string | null; payload: { application_id?: string } };
type Event = { id: string; event_type: string; details: Record<string, unknown>; created_at: string };
const statuses = ["shortlisted", "resume_generated", "application_prepared", "awaiting_approval", "under_review", "interview", "assessment", "rejected", "offer", "withdrawn", "failed", "submitted"];

export default function TrackerPage() {
  const [items, setItems] = useState<Application[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [selected, setSelected] = useState<Preview | null>(null);
  const [events, setEvents] = useState<Record<string, Event[]>>({});
  const [expanded, setExpanded] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [statusDrafts, setStatusDrafts] = useState<Record<string, string>>({});
  const [evidence, setEvidence] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const apiOrigin = API.replace(/\/api\/v1\/?$/, "");

  async function load() {
    const [appData, notificationData] = await Promise.all([request("/applications"), request("/notifications")]);
    setItems(appData.items); setNotifications(notificationData.items);
  }
  useEffect(() => { if (!token()) { window.location.href = "/login"; return; } load().catch(e => setError(e.message)); }, []);

  async function review(id: string) {
    try { const data = await request(`/applications/${id}/preview`); setSelected(data); setConfirm(false); setError(""); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not load application preview"); }
  }
  async function approve() {
    if (!selected || !confirm) return;
    try {
      const result = await request(`/applications/${selected.id}/approval`, { method: "POST", body: JSON.stringify({ snapshot_hash: selected.preview_hash, confirm: true }) });
      setNotice(`${result.message} Approval expires at ${new Date(result.expires_at).toLocaleTimeString()}.`); setSelected(null); await load(); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Approval could not be recorded"); }
  }
  async function updateStatus(application: Application) {
    const next = statusDrafts[application.id] ?? application.status;
    try {
      const result = await request(`/applications/${application.id}`, { method: "PATCH", body: JSON.stringify({ status: next,
        submission_evidence: next === "submitted" ? evidence[application.id] : undefined }) });
      setNotice(next === "submitted" ? "Submission recorded from your confirmation evidence. ApplyPilot did not submit the application." : `Status updated to ${result.status.replaceAll("_", " ")}.`);
      await load(); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Status update failed"); }
  }
  async function toggleEvents(id: string) {
    if (expanded === id) { setExpanded(null); return; }
    try { const data = await request(`/applications/${id}/events`); setEvents(current => ({ ...current, [id]: data.items })); setExpanded(id); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not load history"); }
  }
  async function markRead(item: Notification) {
    await request(`/notifications/${item.id}`, { method: "PATCH", body: JSON.stringify({ read: true }) }); await load();
  }

  return <div className="main">
    <div className="topline"><a href="/">← Overview</a><a href="/jobs">Discover jobs</a></div>
    <div className="eyebrow">Application tracking</div><h1>Your applications, in one place.</h1>
    <p className="muted">Review prepared applications, record status changes, and keep a traceable activity history.</p>
    {error && <p role="alert" className="alert">{error}</p>}{notice && <p className="success">{notice}</p>}

    {notifications.length > 0 && <section className="card tracker-section"><h2 className="section-title">Notifications</h2>{notifications.slice(0, 8).map(item => <div className={`notification-row ${item.read_at ? "read" : ""}`} key={item.id}><div><strong>{item.title}</strong><p className="muted">{item.message}</p></div>{!item.read_at && <button className="button secondary" onClick={() => markRead(item)}>Mark read</button>}</div>)}</section>}

    <section className="tracker-list"><h2 className="section-title">Applications ({items.length})</h2>
      {!items.length && <div className="empty">Create an application from a job to start tracking it.</div>}
      {items.map(item => <article className="card tracker-card" key={item.id}>
        <div className="tracker-heading"><div><h3>{item.title}</h3><p className="muted">{item.company} · Updated {new Date(item.updated_at).toLocaleString()}</p></div><span className="pill">{item.status.replaceAll("_", " ")}</span></div>
        {item.submitted_at && <p className="muted">Recorded submitted {new Date(item.submitted_at).toLocaleString()} · Evidence reported by you: {item.submission_evidence?.details}</p>}
        <div className="action-row tracker-actions">
          {item.status === "application_prepared" && <button className="button" onClick={() => review(item.id)}>Review and approve</button>}
          <button className="button secondary" onClick={() => toggleEvents(item.id)}>{expanded === item.id ? "Hide history" : "Activity history"}</button>
          <select aria-label={`Update status for ${item.title}`} value={statusDrafts[item.id] ?? item.status} onChange={e => setStatusDrafts(current => ({ ...current, [item.id]: e.target.value }))}>{statuses.map(status => <option key={status} value={status}>{status.replaceAll("_", " ")}</option>)}</select>
          <button className="button secondary" onClick={() => updateStatus(item)}>Save status</button>
        </div>
        {(statusDrafts[item.id] ?? item.status) === "submitted" && item.status !== "submitted" && <label className="evidence-field">Submission confirmation evidence<input minLength={8} value={evidence[item.id] ?? ""} onChange={e => setEvidence(current => ({ ...current, [item.id]: e.target.value }))} placeholder="Confirmation number or confirmation message" /></label>}
        {expanded === item.id && <ol className="event-list">{(events[item.id] ?? []).map(event => <li key={event.id}><strong>{event.event_type.replaceAll("_", " ")}</strong><span className="muted">{new Date(event.created_at).toLocaleString()}</span>{typeof event.details.to === "string" && <span className="muted"> {String(event.details.from)} → {String(event.details.to)}</span>}</li>)}</ol>}
      </article>)}
    </section>

    {selected && <section className="card review-card"><div className="tracker-heading"><div><div className="eyebrow">Approval review</div><h2>{selected.job.company} · {selected.job.title}</h2></div><button className="button secondary" onClick={() => setSelected(null)}>Close</button></div>
      <p className="muted">Review the exact prepared package below. Approval is bound to this preview and expires after 15 minutes.</p>
      {selected.tasks.some(task => task.screenshot_available) && <a className="inline-link" href={`${apiOrigin}/api/v1/applications/${selected.id}/screenshot`} target="_blank" rel="noreferrer">View completed-form screenshot</a>}
      <h3>Form fields</h3><ul className="mapped-fields">{(selected.package.form.fields ?? []).map((field, index) => <li key={`${field.label}-${index}`}><span>{field.label || "Unnamed field"}</span><span className="muted">{field.filled ? `Filled ${field.mapped_to}: ${field.candidate_value ?? "document attached"}` : field.required ? "Required; human input needed" : "Left blank"}</span></li>)}</ul>
      {(selected.package.form.warnings ?? []).map(warning => <p className="alert" key={warning}>{warning}</p>)}
      {selected.package.documents.resume && <p>Tailored resume: <a className="inline-link" href={`${apiOrigin}${selected.package.documents.resume.download_path}`} target="_blank" rel="noreferrer">Download PDF</a></p>}
      {selected.package.documents.cover_letter && <details><summary>Cover letter draft (not uploaded by this automation)</summary><p style={{ whiteSpace: "pre-wrap", lineHeight: 1.7 }}>{selected.package.documents.cover_letter.content}</p></details>}
      {selected.package.form.required_missing?.length ? <p className="alert">Approval is blocked until required fields are completed: {selected.package.form.required_missing.join(", ")}</p> : <>
        <label className="approval-check"><input type="checkbox" checked={confirm} onChange={e => setConfirm(e.target.checked)} /> I reviewed this application package and approve this specific application.</label>
        <button className="button" disabled={!confirm} onClick={approve}>Confirm approval</button>
      </>}
      <p className="muted">This approval records your authorization. ApplyPilot does not submit the form in this phase; you can complete it on the employer site and record its confirmation afterward.</p>
    </section>}
  </div>;
}
