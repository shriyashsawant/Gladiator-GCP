// Small helpers for the inbox. The server decides the tabs, the order and the pages.

export const PAGE_SIZE = 10; // the same as the server's, in cases/schemas.py
export const pageCount = (total: number) => Math.max(1, Math.ceil(total / PAGE_SIZE));

// One after another, so the AI's rate limit is not hit. Three failures in a row stop it.
export async function processEach(
  ids: string[], process: (id: string) => Promise<unknown>, progress: (done: number) => void,
) {
  let done = 0, failed = 0, inARow = 0;
  for (const id of ids) {
    if (inARow === 3) break;
    progress(done + failed + 1);
    try {
      await process(id);
      done += 1;
      inARow = 0;
    } catch {
      failed += 1;
      inARow += 1;
    }
  }
  return { done, failed, left: ids.length - done - failed };
}

export function deadlineLabel(value: string | null): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "Deadline not set";
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}
