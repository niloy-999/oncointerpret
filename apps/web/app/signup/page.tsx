"use client";
import { useState, type FormEvent } from "react";
import { Brand, ThemeToggle } from "@/components/shell";
import { Button, Field, ResearchNotice } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Link } from "@/lib/nav";

export default function SignupPage() {
  const { info } = useAuth();
  const [f, setF] = useState({ full_name: "", email: "", organization: "", reason: "", password: "", confirm: "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    if (f.password !== f.confirm) { setErr("The two passwords do not match"); return; }
    setBusy(true);
    try {
      await api.post("/auth/signup", { full_name: f.full_name, email: f.email, organization: f.organization || null, reason: f.reason || null, password: f.password });
      setDone(true);
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Request failed"); }
    finally { setBusy(false); }
  }
  return (
    <div className="login">
      <div className="login-top"><ThemeToggle /></div>
      {done ? (
        <div className="login-card signup-card" role="status">
          <Brand />
          <h1>Request received</h1>
          <p>Thank you. An administrator will review your request. You will be able to sign in once it is approved.</p>
          <Link href="/login" className="btn primary">Back to sign in</Link>
        </div>
      ) : (
        <form className="login-card signup-card" onSubmit={submit} aria-labelledby="su-h">
          <Brand />
          <h1 id="su-h">Request access</h1>
          <p className="muted">Create an account request. Each account is reviewed by an administrator and gets its own private workspace.</p>
          <Field label="Full name" htmlFor="su-n"><input id="su-n" required minLength={2} autoComplete="name" value={f.full_name} onChange={set("full_name")} /></Field>
          <Field label="Work email" htmlFor="su-e"><input id="su-e" type="email" required autoComplete="username" value={f.email} onChange={set("email")} /></Field>
          <Field label="Organization" htmlFor="su-o"><input id="su-o" autoComplete="organization" value={f.organization} onChange={set("organization")} /></Field>
          <Field label="What will you use it for?" htmlFor="su-r" hint="Helps the administrator decide"><textarea id="su-r" maxLength={1000} value={f.reason} onChange={set("reason")} /></Field>
          <Field label="Password" htmlFor="su-p" hint="At least 12 characters"><input id="su-p" type="password" required minLength={12} autoComplete="new-password" value={f.password} onChange={set("password")} /></Field>
          <Field label="Confirm password" htmlFor="su-c"><input id="su-c" type="password" required minLength={12} autoComplete="new-password" value={f.confirm} onChange={set("confirm")} /></Field>
          {err && <p className="form-error" role="alert">{err}</p>}
          <Button type="submit" variant="primary" disabled={busy}>{busy ? "Sending…" : "Request access"}</Button>
          <p className="muted center">Already approved? <Link href="/login">Sign in</Link></p>
          <ResearchNotice text={info?.research_use_notice ?? "Research use only — not for clinical decision-making."} />
        </form>
      )}
    </div>
  );
}
