// One fetch wrapper for both features: the signed-in user (standalone: the X-User-Id dev header), JSON bodies,
// Idempotency-Key on mutations that need it, and problem+json errors thrown as ApiError with the API's `code`.
import { currentUser } from "@/shared/user";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public reason?: string,
  ) {
    super(message);
  }
}

const FRIENDLY: Record<string, string> = {
  entitlement_exceeded: "You've used this feature's credits on your plan for now.",
  ai_unavailable: "The AI service is busy or unreachable. Please try again in a moment.",
  feature_unavailable: "That isn't available yet.",
  api_unreachable: "The API isn't running (start it with: cd backend && uv run python manage.py runserver).",
};

export function friendly(err: unknown): string {
  if (err instanceof ApiError) return FRIENDLY[err.code] ?? err.message;
  return err instanceof Error ? err.message : "Something went wrong.";
}

export function newKey(): string {
  return crypto.randomUUID();
}

// `form` sends multipart (audio answers, recording pieces) instead of a JSON body. `keepalive` lets a small request
// finish after the page navigates or closes (the last proctoring batch). `as` signs the request in as another
// standalone user (the recruiter pages use the seeded "recruiter"); knxt has real sign-in instead.
type Options = { method?: string; body?: unknown; form?: FormData; idempotencyKey?: string; accept?: string; keepalive?: boolean; as?: string };

export async function rawFetch(path: string, { method = "GET", body, form, idempotencyKey, accept = "application/json", keepalive, as }: Options = {}): Promise<Response> {
  const headers: Record<string, string> = { Accept: accept, "X-User-Id": as ?? currentUser() };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  let res: Response;
  try {
    res = await fetch(`/api/v1/${path}`, { method, headers, keepalive, body: form ?? (body === undefined ? undefined : JSON.stringify(body)) });
  } catch {
    throw new ApiError(0, "api_unreachable", FRIENDLY.api_unreachable);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new ApiError(res.status, data.code ?? "error", data.detail ?? res.statusText, data.reason);
  }
  return res;
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const res = await rawFetch(path, options);
  return (res.status === 204 ? null : await res.json()) as T;
}
