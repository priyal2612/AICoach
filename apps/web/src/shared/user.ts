// The candidate. This POC has no sign-in: everyone is the guest (the API creates that user on first use).
// In knxt-platform this is the session cookie.
export const GUEST = "guest";

export function currentUser(): string {
  return GUEST;
}
