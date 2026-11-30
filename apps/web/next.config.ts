import type { NextConfig } from "next";

// Standalone: the browser calls /api/v1/* on this origin and Next forwards it to Django (one origin: no CORS,
// and the microphone/camera work on localhost). In knxt-platform this is the src/server/knxt proxy that holds
// the httpOnly tokens instead.
const API = process.env.CAREER_API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // The dev server only serves its scripts to localhost by default; opened as 127.0.0.1 the page would render but
  // never hydrate (no button works). Allow both local addresses.
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${API}/api/v1/:path*` },
      // POC only: the Sarvam voice agent server (AICoach/poc/sarvam_voice_agent) holds the Sarvam key.
      { source: "/poc-api/sarvam/:path*", destination: `${process.env.SARVAM_POC_URL ?? "http://127.0.0.1:3200"}/:path*` },
    ];
  },
};

export default config;
