/** The illustrative kitchen docket uses the same rupees and tool names as the app. */
export type ChatItem =
  | { id: string; at: number; kind: "user" | "assistant"; text: string }
  | { id: string; at: number; kind: "tool"; tool: string; args: string; result: string };

export const CHAT: readonly ChatItem[] = [
  { id: "u1", at: 0, kind: "user", text: "Masala dosa for two, vegetarian, under ₹600. No peanuts." },
  { id: "t1", at: 1, kind: "tool", tool: "search_restaurants", args: '"masala dosa", veg', result: "Matches" },
  { id: "t2", at: 2, kind: "tool", tool: "get_menu", args: "Sweet Corner 85", result: "Safe dishes" },
  { id: "t3", at: 3, kind: "tool", tool: "add_to_cart", args: "2 × masala dosa", result: "₹544" },
  { id: "a1", at: 4, kind: "assistant", text: "Two masala dosas, ₹544 total — vegetarian, with no peanuts listed. Shall I place it?" },
  { id: "u2", at: 5, kind: "user", text: "Yes, place it." },
  { id: "t4", at: 6, kind: "tool", tool: "place_order", args: "confirmation_id", result: "Order placed" },
  { id: "a2", at: 7, kind: "assistant", text: "Done. Your order is with the kitchen and should reach you in about 23 minutes." },
];

interface DocketLine {
  id: string;
  at: number;
  left: string;
  right?: string;
  tone?: "head" | "rule" | "total" | "note";
}
export const DOCKET: readonly DocketLine[] = [
  { id: "h1", at: 3, left: "SWEET CORNER 85", tone: "head" },
  { id: "h2", at: 3, left: "Kitchen docket · demo", tone: "note" },
  { id: "r1", at: 3, left: "", tone: "rule" },
  { id: "i1", at: 3, left: "2 × Masala dosa", right: "272 each" },
  { id: "i2", at: 3, left: "Vegetarian", right: "✓" },
  { id: "i3", at: 3, left: "No listed peanut", right: "✓" },
  { id: "r2", at: 3, left: "", tone: "rule" },
  { id: "t", at: 4, left: "TOTAL", right: "₹544", tone: "total" },
  { id: "r3", at: 6, left: "", tone: "rule" },
  { id: "o", at: 6, left: "ORDER PLACED", right: "via MCP" },
  { id: "e", at: 7, left: "ETA", right: "23 min" },
];
export const LAST_STEP = 7;
export const STEP_DELAYS = [700, 1000, 900, 900, 1400, 1200, 1000, 1000];
export const SCREEN_READER_SUMMARY = "Example order of two vegetarian masala dosas for ₹544. The assistant searches for a dish, reads the menu, builds the cart and shows the bill before asking for confirmation. The order is placed after the user says yes. This is a demo; nothing is ordered.";
