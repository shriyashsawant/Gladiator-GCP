// The one data cache, so signing out can clear it.
import { QueryClient } from "@tanstack/react-query";

// Data is read once and kept: it is read again only after a change here, or on Reload.
export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: Infinity, refetchOnWindowFocus: false } },
});
