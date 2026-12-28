import { api, ApiError } from "@/lib/api-client";
import type { CaseRecord } from "./types";

export type EmailInput = { file: File } | {
  number: number;
  sender: string;
  subject: string;
  body: string;
};

export type EmailResult = { label: string } & ({ case: CaseRecord } | { error: string });

export async function submitEmails(emails: EmailInput[], token: string): Promise<EmailResult[]> {
  const results: EmailResult[] = [];
  // Use the single-email routes in order so a failure affects only that email.
  for (const email of emails) {
    const label = "file" in email ? email.file.name : `Manual email ${email.number}`;
    try {
      let item: CaseRecord;
      if ("file" in email) {
        const form = new FormData();
        form.append("file", email.file);
        item = await api<CaseRecord>("/cases/eml", token, { method: "POST", body: form });
      } else {
        const { sender, subject, body } = email;
        item = await api<CaseRecord>("/cases", token, {
          method: "POST",
          body: JSON.stringify({ sender, subject, body }),
        });
      }
      results.push({ label, case: item });
    } catch (error) {
      const message = error instanceof ApiError ? error.message : "Could not submit the email. Please try again.";
      results.push({ label, error: message });
    }
  }
  return results;
}
