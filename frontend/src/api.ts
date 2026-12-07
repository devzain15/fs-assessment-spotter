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

const PHOTON_URL = "https://photon.komoot.io/api";

/**
 * Place suggestions. The Django API is asked first (it caches results); if it
 * cannot reach the geocoder, the browser asks the geocoder directly.
 */
export async function searchPlaces(query: string, signal: AbortSignal): Promise<Place[]> {
  try {
    return await request(`/api/geocode/?q=${encodeURIComponent(query)}`, { signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    return searchPhoton(query, signal);
  }
}

interface PhotonFeature {
  geometry: { coordinates: [number, number] };
  properties: Record<string, string | undefined>;
}

async function searchPhoton(query: string, signal: AbortSignal): Promise<Place[]> {
  const url = `${PHOTON_URL}?q=${encodeURIComponent(query)}&limit=6&lang=en`;
  const body = await request<{ features: PhotonFeature[] }>(url, { signal });
  const places = body.features.map(({ geometry, properties: p }) => {
    const street = [p.housenumber, p.street].filter(Boolean).join(" ");
    const parts = [p.name, street, p.city, p.state, p.country].filter(Boolean);
    return {
      label: [...new Set(parts)].join(", "),
      lon: geometry.coordinates[0],
      lat: geometry.coordinates[1],
    };
  });
  return places.filter((place, i) => places.findIndex((p) => p.label === place.label) === i);
}

export function planTrip(trip: TripRequest): Promise<Plan> {
  return request("/api/plan/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(trip),
  });
}
