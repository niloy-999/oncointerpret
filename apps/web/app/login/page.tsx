"use client";
import { useEffect, useState, type FormEvent } from "react";
import { Brand, ThemeToggle } from "@/components/shell";
import { Button, ResearchNotice } from "@/components/ui";
import { ApiError, DEMO_STATIC } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Link, useRouter } from "@/lib/nav";

export default function LoginPage() {
  const { login, user, ready, info } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (ready && user) router.replace("/"); }, [ready, user, router]);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try { await login(email, password); router.replace("/"); }
    catch (x) { setErr(x instanceof ApiError ? x.message : "Sign-in failed"); }
    finally { setBusy(false); }
  }
  return (
    <div className="login">
      <div className="login-top"><ThemeToggle /></div>
      <form className="login-card" onSubmit={submit} aria-labelledby="login-h">
        <Brand />
        <h1 id="login-h">Sign in</h1>
        {DEMO_STATIC && <p className="muted">Static demo mode is on: the interface runs read-only from bundled synthetic data. <a href="/">Open the dashboard</a>.</p>}
        <div className="field"><label htmlFor="email">Email</label><input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div className="field"><label htmlFor="password">Password</label><input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        {err && <p className="form-error" role="alert">{err}</p>}
        <Button type="submit" variant="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        {!DEMO_STATIC && info?.signup_enabled !== false && <p className="muted center">New here? <Link href="/signup">Request access</Link></p>}
        <ResearchNotice text={info?.research_use_notice ?? "Research use only — not for clinical decision-making."} />
      </form>
    </div>
  );
}
