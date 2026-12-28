import { useRef, useState, type FormEvent } from "react";
import type { EmailInput, EmailResult } from "./email-submission";

type Props = {
  pending: boolean;
  submit: (emails: EmailInput[]) => Promise<EmailResult[]>;
};

export function EmailIntake({ pending, submit }: Props) {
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
    const results = await submit(drafts.map((number) => ({
      number,
      sender: String(fields.get(`sender-${number}`) ?? "").trim(),
      subject: String(fields.get(`subject-${number}`) ?? "").trim(),
      body: String(fields.get(`body-${number}`) ?? "").trim(),
    })));
    // Keep failed drafts in the form so the user can edit and retry them.
    setDrafts(drafts.filter((_, index) => "error" in results[index]));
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
              if (files.length) void submit(files.map((file) => ({ file })));
            }} />
        </label>
        {!drafts.length && <button className="button-secondary" type="button" disabled={pending} onClick={addDraft}>
          Enter email manually
        </button>}
        {pending && <p role="status" className="text-sm text-slate-600">Submitting emails…</p>}
      </div>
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
