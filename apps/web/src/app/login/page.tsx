"use client";

import { FormEvent, useState } from "react";
import { API } from "@/lib/api";

export default function LoginPage() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(""); setBusy(true);
    const data = new FormData(event.currentTarget);
    try {
      const email = String(data.get("email"));
      const password = String(data.get("password"));
      if (mode === "register") {
        const created = await fetch(`${API}/auth/register`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
        if (!created.ok) throw new Error((await created.json()).detail ?? "Could not create account");
      }
      const body = new URLSearchParams({ username: email, password });
      const response = await fetch(`${API}/auth/login`, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body });
      if (!response.ok) throw new Error((await response.json()).detail ?? "Could not sign in");
      const result = await response.json(); window.localStorage.setItem("applypilot_token", result.access_token); window.location.href = "/profile";
    } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong"); }
    finally { setBusy(false); }
  }
  return <main className="main" style={{ maxWidth: 540, paddingTop: 70 }}><a className="brand" href="/">ApplyPilot <span>AI</span></a><section className="card" style={{ marginTop: 30 }}><div className="eyebrow">Your career workspace</div><h1>{mode === "login" ? "Welcome back" : "Create your account"}</h1><p className="muted">Your profile and applications stay in your workspace.</p><form onSubmit={submit} style={{ display: "grid", gap: 14, marginTop: 24 }}><label>Email<input name="email" type="email" required autoComplete="email" /></label><label>Password<input name="password" type="password" minLength={12} required autoComplete={mode === "login" ? "current-password" : "new-password"} /></label>{error && <p role="alert" style={{ color: "#b42318" }}>{error}</p>}<button className="button" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button></form><p className="muted" style={{ marginTop: 20 }}>{mode === "login" ? "New to ApplyPilot?" : "Already have an account?"} <button className="link-button" onClick={() => setMode(mode === "login" ? "register" : "login")}>{mode === "login" ? "Create an account" : "Sign in"}</button></p></section></main>;
}
