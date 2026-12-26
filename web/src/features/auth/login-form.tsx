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
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <p className="text-sm font-semibold text-blue-700">Email Dispute Desk</p>
      <h1 className="mt-2 text-3xl font-semibold">Sign in</h1>
      <p className="mt-3 text-slate-600">Open your inbox and review customer emails.</p>
      <form onSubmit={submit} className="mt-8 space-y-5">
        <div>
          <label htmlFor="username" className="block font-medium">Username</label>
          <input id="username" name="username" autoComplete="username" required maxLength={50}
            className="mt-2 w-full rounded-lg border border-slate-300 bg-white p-3" />
        </div>
        <div>
          <label htmlFor="password" className="block font-medium">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password"
            required maxLength={200} className="mt-2 w-full rounded-lg border border-slate-300 bg-white p-3" />
        </div>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <button disabled={pending} type="submit"
          className="w-full rounded-lg bg-blue-700 p-3 font-semibold text-white disabled:opacity-50">
          {pending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
