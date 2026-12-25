/** The one-time token in an emailed link's "#token=…", or null when it isn't there. */
export function tokenFromHash(hash: string): string | null {
  const token = new URLSearchParams(hash.replace(/^#/, "")).get("token")?.trim();
  return token && /^[\w-]{10,200}$/.test(token) ? token : null;
}
