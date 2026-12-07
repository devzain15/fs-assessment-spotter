import type { Place, Plan, TripRequest } from "./types";

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  if (!response.ok) throw new Error(await errorMessage(response));
  return response.json();
}

/** Turn a DRF error body ({detail} or {field: [messages]}) into one sentence. */
async function errorMessage(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    const first = Object.values(body).flat(2)[0];
    if (typeof first === "string") return first;
  } catch {
    // fall through to the generic message
  }
  return `Request failed (${response.status}).`;
}

export function searchPlaces(query: string, signal: AbortSignal): Promise<Place[]> {
  return request(`/api/geocode/?q=${encodeURIComponent(query)}`, { signal });
}

export function planTrip(trip: TripRequest): Promise<Plan> {
  return request("/api/plan/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(trip),
  });
}
