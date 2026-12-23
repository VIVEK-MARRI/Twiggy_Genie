/** Types and calls for the Twiggy REST API. The session is an http-only cookie. */

export type Diet = "veg" | "jain" | "eggetarian" | "nonveg";
export type OrderStatus = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";

export interface Profile {
  id: string;
  name: string;
  email: string;
  city: string;
  address: string;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
}
export interface CartLine {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type: string;
  spice_level: number;
  allergens: string[];
  added_by: string;
}
export interface Cart {
  restaurant_id: string | null;
  restaurant_name: string | null;
  items: CartLine[];
  item_count: number;
  total: number;
  eta_minutes: number | null;
  order_limit: number | null;
  avoid_allergens: string[];
  warnings: string[];
}
export interface Preview {
  restaurant_name: string;
  items: CartLine[];
  total: number;
  delivery_address: string;
  eta_minutes: number;
  warnings: string[];
}
export interface Order {
  order_id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: { dish_id: string; name: string; quantity: number; unit_price: number }[];
  total: number;
  delivery_address: string;
  eta_minutes: number;
  minutes_remaining: number;
  placed_at: string;
  timeline: { status: OrderStatus; at: string }[];
  can_cancel: boolean;
}
export interface Dish {
  dish_id: string;
  name: string;
  price: number;
  veg_type: string;
  spice_level: number;
  allergens: string[];
  eta_minutes: number;
  restaurant_name: string;
}
export interface MenuDish extends Dish {
  allowed: boolean;
  blocked_reasons: string[];
}
export interface Suggestions {
  headline: string;
  weather: string | null;
  suggestions: { title: string; reason: string; message: string; dish: Dish | null }[];
}
export interface GroupInfo {
  code: string;
  host_name: string;
  restaurant_name: string;
  city: string;
  guests: string[];
}
export interface GroupView {
  group: GroupInfo;
  you: string;
  dishes: MenuDish[];
  cart: CartLine[];
  total: number;
}
export interface TokenInfo {
  id: string;
  label: string;
  created_at: string;
  expires_at: string;
}

export class ApiError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Sent on `window` when the server no longer knows this login. */
export const SIGNED_OUT = "twiggy:signed-out";

/** Turn any failed response into a message a person can act on. */
async function toError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  if (response.status === 401 && body?.error?.code !== "NOT_A_GUEST") window.dispatchEvent(new Event(SIGNED_OUT));
  if (body?.error) return new ApiError(body.error.code, body.error.message, response.status);
  if (Array.isArray(body?.detail)) {
    const first = body.detail[0];
    const field = String(first?.loc?.at(-1) ?? "").replaceAll("_", " ");
    return new ApiError("INVALID", `Check ${field || "the form"}: ${first?.msg ?? "not valid"}.`, response.status);
  }
  return new ApiError("HTTP", "Twiggy did not answer. Check your connection and try again.", response.status);
}

export async function call<T>(method: string, path: string, body?: unknown, headers: HeadersInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new ApiError("OFFLINE", "You seem to be offline. Try again when you are connected.", 0);
  });
  if (!response.ok) throw await toError(response);
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

export interface ServerEvent {
  name: string;
  data: any;
}

/** Split a server-sent event stream into events. Chunks may end anywhere, even inside a character. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ServerEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const name = /^event: (.+)$/m.exec(block)?.[1];
      const data = /^data: (.+)$/m.exec(block)?.[1];
      if (name && data) yield { name, data: JSON.parse(data) };
    }
    if (done) return;
  }
}

export async function* sendChat(message: string, sessionId: string | null): AsyncGenerator<ServerEvent> {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!response.ok || !response.body) throw await toError(response);
  yield* readEvents(response.body);
}

export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;
