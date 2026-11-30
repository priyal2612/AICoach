import { Card } from "@/shared/components/ui";

// Coding rounds need an isolated code sandbox (execution/coding_sandbox/README.md); until it exists the server
// refuses coding sessions, and this is all the UI shows.
export function CodingNotice() {
  return <Card>Coding rounds are coming soon. Try a mock interview or an MCQ test meanwhile.</Card>;
}
