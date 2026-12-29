// Small helpers for the inbox. The server decides the tabs, the order and the pages.

export const pageCount = (total: number) => Math.max(1, Math.ceil(total / 20));

export function deadlineLabel(value: string | null): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "Deadline not set";
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
