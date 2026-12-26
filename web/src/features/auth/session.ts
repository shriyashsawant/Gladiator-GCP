export type Session = {
  token: string;
  userId: string;
  role: "customer_support_agent" | "dispute_resolution_officer";
  expiresAt: number;
};

// These claims only control the screen. The backend must authorize every request.
export function readSession(token: string): Session {
  const encoded = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  const claims = JSON.parse(atob(encoded));
  if (!["customer_support_agent", "dispute_resolution_officer"].includes(claims.role)) {
    throw new Error("This inbox is available to support agents and dispute officers.");
  }
  if (typeof claims.sub !== "string" || typeof claims.exp !== "number" || claims.exp * 1000 <= Date.now()) {
    throw new Error("Your session has expired. Please sign in again.");
  }
  return { token, userId: claims.sub, role: claims.role, expiresAt: claims.exp * 1000 };
}
