import type { MacroItem, Stock } from "./types";

export class ApiError extends Error {}

const START_HINT = "Start it with: python run.py";

async function request<T>(url: string): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url);
  } catch {
    throw new ApiError(`Cannot reach the backend. ${START_HINT}`);
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    if (body?.detail) throw new ApiError(String(body.detail));
    // No JSON body: the dev proxy could not reach the backend.
    throw new ApiError(
      `Backend unavailable (HTTP ${res.status}). ${START_HINT}`,
    );
  }
  return res.json();
}

// The same URL requested twice at once (React StrictMode does this in dev) shares one request,
// so a slow analysis is never started twice.
const inFlight = new Map<string, Promise<unknown>>();

function get<T>(url: string): Promise<T> {
  let pending = inFlight.get(url) as Promise<T> | undefined;
  if (!pending) {
    pending = request<T>(url).finally(() => inFlight.delete(url));
    inFlight.set(url, pending);
  }
  return pending;
}

export const fetchStock = (ticker: string) =>
  get<Stock>(`/api/analyze/${encodeURIComponent(ticker)}`);
export const fetchMacro = () => get<MacroItem[]>("/api/macro");
