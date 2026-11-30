import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AppShell } from "@/shared/components/AppShell";
import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "KonnectNXT Career AI", description: "AI Coach and AI Interview" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
