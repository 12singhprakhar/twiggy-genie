export type Profile = {
  address: string | null;
  city: string;
  diet: string;
  allergens: string[];
  default_budget_paise: number | null;
  pin: { lat: number; lng: number } | null;
};
export type ETA = { minutes: number; basis: string };
export type Venue = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  is_open: boolean;
  available_now: boolean;
  rating: number;
  open_hours: string;
};
export type Dish = {
  id: string;
  name: string;
  restaurant_id: string;
  price_paise: number;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  eligible: boolean;
  reasons: string[];
  eta: ETA | null;
  rating: number;
  prep_minutes: number;
};
export type Match = Venue & {
  matching_dishes: Dish[];
  eta: ETA | null;
  from_price_paise: number;
};
export type Page<T> = { items: T[]; next_cursor: number | null };
type Totals = {
  items: {
    dish_id: string;
    name: string;
    quantity: number;
    unit_price_paise: number;
    line_total_paise: number;
  }[];
  subtotal_paise: number;
  delivery_paise: number;
  total_paise: number;
  eta: ETA | null;
};
export type Cart = Totals & {
  cart_id: string;
  version: number;
  restaurant: Venue | null;
  limits: {
    max_eta_minutes: number | null;
    diet: string | null;
    exclude_allergens: string[];
  };
  profile_diet: string;
  profile_allergens: string[];
  effective_cap_paise: number | null;
  default_budget_paise: number | null;
  warnings: string[];
  violations: string[];
};
export type Order = Totals & {
  order_id: string;
  status: string;
  restaurant_id: string;
  events: { status: string; occurred_at: string }[];
};
export type Thread = { id: string; title?: string; created_at: string };
export type Preview = {
  type: "confirmation_required";
  challenge: string;
  cart: Cart;
  expires_at: string;
  high_value: boolean;
  requires_extra_approval: boolean;
  destination: string;
  total_paise: number;
};
export type Trace = {
  type: "tool_call_start" | "tool_call_result";
  tool: string;
  summary: string;
  status: "ok" | "running" | "rejected";
};
export type Results = {
  type: "recommendations";
  restaurants: Match[];
  dishes: Dish[];
};
export type Message = {
  role: "user" | "assistant";
  text: string;
  trace?: Trace[];
  order?: Order;
  results?: Results;
};
export type Detail = Thread & {
  history: Message[];
  context: { preview?: Preview };
};
export type StreamEvent =
  | Preview
  | Trace
  | Results
  | { type: "message_start"; conversation_id: string }
  | { type: "done" }
  | { type: "cart_updated"; cart: Cart }
  | { type: "order_status_updated" | "order_placed"; order: Order }
  | { type: "text_delta"; text: string }
  | { type: "error"; code: string };
export const money = (p: number) =>
  "₹" +
  (p / 100).toLocaleString("en-IN", { minimumFractionDigits: p % 100 ? 2 : 0 });
export const pretty = (s: string) =>
  s
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/^./, (c) => c.toUpperCase());
export const date = (s: string) =>
  new Date(s).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
export const diets: Record<string, string> = {
  veg: "Vegetarian",
  nonveg: "Non-vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
};
export const cities = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Chennai",
  "Pune",
];
export const allergens = [
  "peanut",
  "tree_nut",
  "dairy",
  "egg",
  "soy",
  "gluten",
  "shellfish",
];
