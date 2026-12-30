export type Session = {
  token: string;
  userId: string;
  role: "customer_support_agent" | "dispute_resolution_officer" | "administrator";
  expiresAt: number;
};

export const ROLE_NAMES: Record<string, string> = {
  customer_support_agent: "Support agent",
  dispute_resolution_officer: "Dispute officer",
  administrator: "Administrator",
  system: "Automatic", // the AI's own history entries
};

// These claims only control the screen. The backend must authorize every request.
export function readSession(token: string): Session {
  const encoded = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const claims = JSON.parse(atob(encoded));
  if (!["customer_support_agent", "dispute_resolution_officer", "administrator"].includes(claims.role)) {
    throw new Error("This account has no screen.");
  }
  if (typeof claims.sub !== "string" || typeof claims.exp !== "number" || claims.exp * 1000 <= Date.now()) {
    throw new Error("Your session has expired. Please sign in again.");
  }
  return { token, userId: claims.sub, role: claims.role, expiresAt: claims.exp * 1000 };
}

// The token is kept in the browser, so a reload or restart does not sign the person out.
const KEY = "edm-token";

export function saveToken(token: string | null): void {
  if (token) localStorage.setItem(KEY, token);
  else localStorage.removeItem(KEY);
}

export function savedSession(): Session | null {
  const token = localStorage.getItem(KEY);
  if (!token) return null;
  try {
    return readSession(token);
  } catch {
    saveToken(null); // expired or damaged
    return null;
  }
}
