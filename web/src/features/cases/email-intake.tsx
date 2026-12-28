// Submitting emails: upload one or many .eml files, or type them in (EDM-01, EDM-02).
"use client";

import { useRef, useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { CaseRecord } from "./types";

type Input = { file: File } | { number: number; sender: string; subject: string; body: string };
export type Result = { label: string; case?: CaseRecord; error?: string };

// One at a time, so a refused email does not stop the others.
export async function submitEmails(emails: Input[], token: string): Promise<Result[]> {
  const results: Result[] = [];
  for (const email of emails) {
    const label = "file" in email ? email.file.name : `Manual email ${email.number}`;
    try {
      let path = "/cases";
      let body: BodyInit;
      if ("file" in email) {
        const form = new FormData();
        form.append("file", email.file);
        [path, body] = ["/cases/eml", form];
      } else {
        body = JSON.stringify({ sender: email.sender, subject: email.subject, body: email.body });
      }
      results.push({ label, case: await api<CaseRecord>(path, token, { method: "POST", body }) });
    } catch (error) {
      results.push({ label, error: error instanceof Error ? error.message : "Could not submit the email." });
    }
  }
  return results;
}

type Props = { token: string; onDone: (results: Result[]) => void };

export function EmailIntake({ token, onDone }: Props) {
  const intake = useMutation({ mutationFn: (emails: Input[]) => submitEmails(emails, token), onSuccess: onDone });
  const pending = intake.isPending;
  const rejected = intake.data?.filter((result) => result.error) ?? [];
  const [drafts, setDrafts] = useState<number[]>([]);
  const nextNumber = useRef(1);

  function addDraft() {
    const number = nextNumber.current++;
    setDrafts((current) => [...current, number]);
  }

  async function submitManual(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || !drafts.length) return;

    const fields = new FormData(event.currentTarget);
    const results = await intake.mutateAsync(drafts.map((number) => ({
      number,
      sender: String(fields.get(`sender-${number}`) ?? "").trim(),
      subject: String(fields.get(`subject-${number}`) ?? "").trim(),
      body: String(fields.get(`body-${number}`) ?? "").trim(),
    })));
    // Keep failed drafts in the form so the user can edit and retry them.
    setDrafts(drafts.filter((_, index) => results[index].error));
  }

  return (
    <section aria-label="Submit emails" className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <label className={`button-primary focus-within:outline focus-within:outline-indigo-600 ${
          pending ? "opacity-50" : "cursor-pointer"
        }`}>
          Upload .eml files
          <input type="file" accept=".eml" multiple className="sr-only" disabled={pending}
            onChange={(event) => {
              const files = Array.from(event.currentTarget.files ?? []);
              event.currentTarget.value = "";
              if (files.length) intake.mutate(files.map((file) => ({ file })));
            }} />
        </label>
        {!drafts.length && <button className="button-secondary" type="button" disabled={pending} onClick={addDraft}>
          Enter email manually
        </button>}
        {pending && <p role="status" className="text-sm text-slate-600">Submitting emails…</p>}
      </div>
      {!!rejected.length && <div role="alert" className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800">
        <p className="font-semibold">Could not submit</p>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {rejected.map((result, index) => (
            <li key={index} className="break-words"><strong>{result.label}</strong> {result.error}</li>
          ))}
        </ul>
      </div>}
      {!!drafts.length && <form className="panel space-y-4" onSubmit={submitManual}>
        {drafts.map((number) => (
          <fieldset key={number} disabled={pending} className="space-y-3 rounded-lg border border-slate-200 p-4">
            <legend className="px-2 font-semibold">Manual email {number}</legend>
            <label className="block text-sm font-medium">Sender email
              <input className="field" type="email" name={`sender-${number}`} required maxLength={254} />
            </label>
            <label className="block text-sm font-medium">Subject
              <input className="field" name={`subject-${number}`} required maxLength={200} />
            </label>
            <label className="block text-sm font-medium">Message
              <textarea className="field" name={`body-${number}`} required maxLength={20_000} rows={4} />
            </label>
            <button className="button-secondary" type="button" aria-label={`Remove manual email ${number}`}
              onClick={() => setDrafts((current) => current.filter((draft) => draft !== number))}>
              Remove
            </button>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-3">
          <button className="button-secondary" type="button" disabled={pending} onClick={addDraft}>
            Add another email
          </button>
          <button className="button-primary" type="submit" disabled={pending}>
            {drafts.length === 1 ? "Submit email" : `Submit ${drafts.length} emails`}
          </button>
        </div>
      </form>}
    </section>
  );
}
