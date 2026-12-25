/**
 * Where the API is. Empty (the default) means the same address as the app: nginx in Docker and Vite's proxy in
 * development forward /api. Set VITE_API_BASE_URL at build time (for example https://api.example.com) to host the
 * frontend apart from the backend; the backend must then allow this app's address in CORS_ORIGINS.
 */
export function apiBase(configured: string | undefined): string {
  return `${(configured ?? "").trim().replace(/\/+$/, "")}/api/v1`;
}

export const API_BASE = apiBase(import.meta.env.VITE_API_BASE_URL as string | undefined);
/** Cookies go only to our own API, never to another site. */
export const API_CREDENTIALS: RequestCredentials = API_BASE.startsWith("/") ? "same-origin" : "include";
