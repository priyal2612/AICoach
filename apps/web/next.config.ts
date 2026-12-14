import type { NextConfig } from "next";

// Standalone: the browser calls /api/v1/* on this origin and Next forwards it to Django (one origin: no CORS). In knxt-platform this is the src/server/knxt proxy that holds
// the httpOnly tokens instead.
const API = process.env.CAREER_API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // A container image gets a self-contained server.js. This file is read at build time, so CAREER_API_URL and
  // NEXT_PUBLIC_* are build arguments there, one image per environment.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  // The dev server only serves its scripts to localhost by default; opened as 127.0.0.1 the page would render but
  // never hydrate (no button works). Allow both local addresses.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API}/api/v1/:path*` }];
  },
};

export default config;
