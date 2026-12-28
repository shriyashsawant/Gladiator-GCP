// The sign-in screen.
"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api-client";
import { readSession, type Session } from "./session";

type Props = { onLogin: (session: Session) => void };

export function LoginForm({ onLogin }: Props) {
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setError("");
    setPending(true);
    try {
      const result = await api<{ access_token: string }>("/login", null, {
        method: "POST",
        body: JSON.stringify({ username: fields.get("username"), password: fields.get("password") }),
      });
      onLogin(readSession(result.access_token));
    } catch (error) {
      setError(error instanceof Error ? error.message : "Unable to sign in. Please try again.");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-900 to-indigo-950 px-4">
      <div className="w-full max-w-sm rounded-2xl bg-white p-8 shadow-2xl">
        <p className="text-sm font-semibold text-indigo-600">✉ Email Dispute Desk</p>
        <h1 className="mt-2 text-2xl font-semibold">Sign in</h1>
        <p className="mt-1 text-sm text-slate-600">Open your inbox and review customer emails.</p>
        <form onSubmit={submit} className="mt-6 space-y-4">
          <label className="block text-sm font-medium">Username
            <input name="username" autoComplete="username" required maxLength={50} className="field" />
          </label>
          <label className="block text-sm font-medium">Password
            <input name="password" type="password" autoComplete="current-password" required maxLength={200} className="field" />
          </label>
          {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
          <button disabled={pending} type="submit" className="button-primary w-full">
            {pending ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}
