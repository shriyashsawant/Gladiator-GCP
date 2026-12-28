// The one data cache, so signing out can clear it.
import { QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient();
