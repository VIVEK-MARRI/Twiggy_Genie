/** Telemetry for the pop-up order pass in the landing hero. Values follow the illustrative order in the app. */
export interface Phase {
  key: "craving" | "search" | "filter" | "plate" | "preview" | "confirm" | "track";
  label: string;
  title: string;
  detail: string;
  tool: string;
}

export const PHASES: readonly Phase[] = [
  {
    key: "craving",
    label: "Your craving",
    title: "Craving received",
    detail: "Masala dosa for two · veg · under ₹600 · no peanuts",
    tool: "genie",
  },
  {
    key: "search",
    label: "Six cities, one search",
    title: "Scanning six city menus",
    detail: "120 kitchens · 3,000 dishes",
    tool: "search_restaurants",
  },
  {
    key: "filter",
    label: "Safety checked in code",
    title: "Unsafe dishes kept out",
    detail: "Veg ✓ · No peanut ✓ · Under ₹600 ✓",
    tool: "get_menu",
  },
  {
    key: "plate",
    label: "Match plated",
    title: "Match plated",
    detail: "Sweet Corner 85 · 2 × Masala Dosa · ₹544",
    tool: "add_to_cart",
  },
  {
    key: "preview",
    label: "Full bill, your call",
    title: "Full bill shown",
    detail: "₹544 of ₹600 · ETA 23 min · awaiting your yes",
    tool: "preview_order",
  },
  {
    key: "confirm",
    label: "You said yes",
    title: "You said yes",
    detail: "Order placed via MCP",
    tool: "place_order",
  },
  {
    key: "track",
    label: "Cooking & on the way",
    title: "Cooking & on the way",
    detail: "Sweet Corner 85 → your door · 23 min",
    tool: "track_order",
  },
];

export const LAST_STEP = PHASES.length - 1;
/** How long each phase stays on screen, in milliseconds. */
export const HOLD = [1300, 2000, 2250, 1700, 1900, 2000, 4200] as const;

/** One home city plus five more, laid out as printer's tags across the pass. */
export interface SearchCity {
  name: string;
  x: number;
  width: number;
  home?: boolean;
}

export const SEARCH_CITIES: readonly SearchCity[] = [
  { name: "Bengaluru", x: 72, width: 94, home: true },
  { name: "Mumbai", x: 173, width: 74 },
  { name: "Delhi", x: 254, width: 62 },
  { name: "Hyderabad", x: 323, width: 94 },
  { name: "Chennai", x: 424, width: 80 },
  { name: "Pune", x: 511, width: 58 },
];

export type DishType = "veg" | "egg" | "nonveg";

export interface DemoDish {
  name: string;
  price: number;
  type: DishType;
  /** Why this dish is left out for the demo's vegetarian, peanut-free order. */
  blocked?: string;
}

/** Real sample rows from the Bengaluru menus. The reel scans all six; the filter separates them. */
export const DEMO_DISHES: readonly DemoDish[] = [
  { name: "Masala Dosa", price: 272, type: "veg" },
  { name: "Lemon Rice", price: 272, type: "veg", blocked: "peanut" },
  { name: "Egg Fried Rice", price: 409, type: "egg", blocked: "egg" },
  { name: "Idli Sambar", price: 286, type: "veg" },
  { name: "Rogan Josh", price: 184, type: "nonveg", blocked: "meat" },
  { name: "Kung Pao Chicken", price: 343, type: "nonveg", blocked: "meat · peanut" },
];

export const SCREEN_READER_SUMMARY =
  "Animated kitchen pass. You ask for two vegetarian masala dosas under ₹600 with no peanuts. Genie scans menus across six Indian cities — 120 kitchens and 3,000 dishes — then code checks every dish: peanut, egg and meat dishes are stamped out, while masala dosa and idli sambar stay safe. Two masala dosas from Sweet Corner 85 are plated with sambar and chutney. The full bill is ₹544 of your ₹600 budget, and nothing is placed until you press YES. After you confirm, the order is placed and a delivery auto-rickshaw carries a tiffin from Sweet Corner 85 to your door in 23 minutes. This is a demo; nothing is ordered.";
