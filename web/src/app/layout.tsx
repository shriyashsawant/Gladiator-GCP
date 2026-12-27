// The page frame shared by every screen.
import type { ReactNode } from "react";

import { Providers } from "./providers";
import "./globals.css";

export const metadata = { title: "Email Dispute Desk" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
