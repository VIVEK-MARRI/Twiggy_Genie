/** Chat state. `applyEvent` is a pure function, so every stream event is easy to test. */
import type { Order, OrderStatus, Preview, ServerEvent } from "./api";
import { rupees } from "./api";

export interface ToolCall {
  id: string;
  name: string;
  arguments: Record<string, any>;
  by: "model" | "code";
  ok?: boolean;
  ms?: number;
  result?: any;
  error?: { code: string; message: string } | null;
}
export interface Message {
  id: string;
  from: "you" | "genie" | "update";
  text: string;
  tools: ToolCall[];
  preview?: Preview;
  order?: Order;
  failed?: boolean;
  stats?: { latency_ms: number; tool_calls: number; llm_calls: number };
}

export function newMessage(from: Message["from"], text = ""): Message {
  return { id: crypto.randomUUID(), from, text, tools: [] };
}

export function applyEvent(message: Message, { name, data }: ServerEvent): Message {
  switch (name) {
    case "text":
      return { ...message, text: message.text + data.delta };
    case "retract":
      // Counted in characters, while JavaScript strings count some emoji as two.
      return { ...message, text: [...message.text].slice(0, -data.characters).join("") };
    case "tool_start":
      return { ...message, tools: [...message.tools, data] };
    case "tool_end":
      return { ...message, tools: message.tools.map((t) => (t.id === data.id ? { ...t, ...data } : t)) };
    case "preview":
      return { ...message, preview: data };
    case "order":
      return { ...message, order: data, preview: undefined };
    case "error":
      return { ...message, text: data.message, failed: true };
    case "done":
      return { ...message, stats: data };
    default:
      return message;
  }
}

const COUNT = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** One plain sentence per tool call, for people who do not read JSON. */
export function describeTool(tool: ToolCall): string {
  const a = tool.arguments;
  const found = tool.result;
  switch (tool.name) {
    case "search_restaurants": {
      const wants = [
        a.query && `“${a.query}”`,
        a.cuisine,
        a.diet,
        a.min_spice && "spicy",
        a.max_spice && "mild",
        a.max_price && `under ${rupees(a.max_price)}`,
        a.max_eta_minutes && `within ${a.max_eta_minutes} min`,
        a.avoid_allergens?.length && `no ${a.avoid_allergens.join(", ").replaceAll("_", " ")}`,
      ].filter(Boolean);
      const outcome = !found
        ? ""
        : found.match === "none"
          ? ": nothing fits exactly"
          : `: ${COUNT(found.restaurants.length, "place", "places")} found`;
      return `Searched ${wants.join(", ") || "nearby food"}${outcome}`;
    }
    case "get_menu":
      return found ? `Read the menu of ${found.restaurant.name}` : "Read a menu";
    case "add_to_cart":
      return tool.ok === false ? "Tried to add a dish" : "Added a dish to your cart";
    case "update_cart_item":
      return a.quantity === 0 ? "Removed a dish" : `Changed the quantity to ${a.quantity}`;
    case "view_cart":
      return "Looked at your cart";
    case "preview_order":
      return "Checked the total, address and safety rules";
    case "place_order":
      return tool.ok === false ? "Order held back" : "Placed the order after your yes";
    case "track_order":
      return "Checked your order";
    case "cancel_order":
      return tool.ok === false ? "Could not cancel" : "Cancelled the order";
    case "get_past_orders":
      return "Looked at your past orders";
    default:
      return tool.name;
  }
}

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: "Order placed",
  ACCEPTED: "Restaurant accepted",
  PREPARING: "Being cooked",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export function statusUpdate(order: Order): string {
  switch (order.status) {
    case "ACCEPTED":
      return `${order.restaurant_name} accepted your order.`;
    case "PREPARING":
      return `${order.restaurant_name} is cooking your food. About ${order.minutes_remaining} minutes to go.`;
    case "OUT_FOR_DELIVERY":
      return `Your food is on its way. About ${order.minutes_remaining} minutes to go.`;
    case "DELIVERED":
      return "Delivered. Enjoy every bite!";
    case "CANCELLED":
      return "Your order was cancelled.";
    default:
      return "Your order is placed.";
  }
}
