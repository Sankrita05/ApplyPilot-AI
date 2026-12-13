import { Activity, ArrowUpRight, BriefcaseBusiness, FileCheck2, FileText, Search, ShieldCheck, Sparkles, Target, UserRound } from "lucide-react";

const links = [
  ["Overview", "/", Activity], ["Discover Jobs", "/jobs", Search], ["Recommended Jobs", null, Target],
  ["Resume Studio", null, FileText], ["Cover Letter Studio", null, FileCheck2],
  ["Application Automation", null, Sparkles], ["Application Tracker", "/tracker", BriefcaseBusiness],
  ["Analytics", null, Activity], ["Profile & Preferences", "/profile", UserRound], ["Settings", null, ShieldCheck],
] as const;

export default function Home() {
  return <div className="shell">
    <aside className="sidebar"><div className="brand">ApplyPilot <span>AI</span></div><nav className="nav">{links.map(([label, href, Icon], i) => href ? <a className={i === 0 ? "active" : ""} href={href} key={label}><Icon size={17} style={{ verticalAlign: "-3px", marginRight: 11 }} />{label}</a> : <span className="nav-disabled" key={label} aria-disabled="true"><Icon size={17} style={{ verticalAlign: "-3px", marginRight: 11 }} />{label}</span>)}</nav></aside>
    <main className="main">
      <div className="topline"><a href="/login">Sign in / create account</a><span className="pill">Research mode</span></div>
      <div className="eyebrow">Your career workspace</div>
      <h1>Good morning. Let’s find your next role.</h1>
      <p className="muted">A clear view of your search, your matches, and what needs your attention.</p>
      <section className="grid">
        {[["Jobs discovered", "—", "Add a search to begin"], ["Strong matches", "—", "Based on your verified profile"], ["Applications", "—", "Prepared and submitted"], ["Pending approval", "—", "You stay in control"]].map(([title, value, hint]) => <div className="card" key={title}><div className="muted">{title}</div><div className="metric">{value}</div><small className="muted">{hint}</small></div>)}
      </section>
      <section className="grid" style={{ gridTemplateColumns: "minmax(0,1.5fr) minmax(280px,1fr)" }}>
        <div className="card"><h2 className="section-title">Your next steps</h2><div className="empty"><UserRound size={24} style={{ color: "#078b83" }} /><p>Set up your profile and add a resume to get started.</p><a href="/profile" className="pill">Complete profile <ArrowUpRight size={13} style={{ verticalAlign: "-2px" }} /></a> <a href="/jobs" className="pill">Import a job</a></div></div>
        <div className="card"><h2 className="section-title">Approval stays with you</h2><p className="muted" style={{ lineHeight: 1.7 }}>Applications are prepared for your review. Nothing is submitted until you approve that specific application.</p><div className="pill"><ShieldCheck size={14} style={{ verticalAlign: "-3px", marginRight: 5 }} /> Human approval required</div></div>
      </section>
      <section className="card"><h2 className="section-title">Recent activity</h2><div className="empty">Your job and application activity will appear here.</div></section>
    </main>
  </div>;
}
