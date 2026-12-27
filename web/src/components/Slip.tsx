import { useState } from "react";
import { ApiError, call, type Cart, type Order, type OrderStatus, type Profile, rupees } from "../api";
import { STATUS_TEXT } from "../chat";
import { Bonus } from "./Bonus";
import { DIETS, plain } from "./ProfileFields";
import { VegMark } from "./VegMark";

const STEPS: OrderStatus[] = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const time = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

interface Props {
  profile: Profile;
  cart: Cart | null;
  order: Order | null;
  awaitingYes: boolean;
  busy: boolean;
  onCart: (cart: Cart) => void;
  onSay: (text: string) => void;
  onDismissOrder: () => void;
}

/** The kitchen slip: the live cart, then the same slip becomes the order tracker. */
export function Slip(props: Props) {
  const { cart, order } = props;
  if (cart && cart.items.length > 0) return <CartSlip {...props} cart={cart} />;
  if (order) return <OrderSlip order={order} onDone={props.onDismissOrder} />;
  return (
    <section className="slip slip-empty" aria-label="Your order">
      <h2>Your order</h2>
      <p>Dishes show up here as Genie finds them. Adjust amounts until the bill looks right — nothing is placed until you say yes.</p>
    </section>
  );
}

function CartSlip({ profile, cart, awaitingYes, busy, onCart, onSay }: Props & { cart: Cart }) {
  const [problem, setProblem] = useState("");
  const [invite, setInvite] = useState("");
  const attempt = async (work: () => Promise<void>) => {
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message : "That did not work. Try again.");
    }
  };
  const setQuantity = (dishId: string, quantity: number) =>
    attempt(async () => onCart(await call<Cart>("PUT", `/cart/items/${dishId}`, { quantity })));
  const share = () =>
    attempt(async () => {
      const group = await call<{ code: string }>("POST", "/groups", {});
      const link = `${location.origin}/g/${group.code}`;
      setInvite(link);
      await navigator.clipboard?.writeText(link).catch(() => undefined);
    });

  const diet = DIETS.find((d) => d.value === profile.diet)?.label;
  const avoided = [...new Set([...profile.allergens, ...cart.avoid_allergens])];
  const rules = [diet === "everything" ? "any diet" : diet, ...avoided.map((a) => `no ${plain(a)}`)];
  // One dish can have several lines in a group order; amounts are set per dish.
  const perDish = (dishId: string) =>
    cart.items.filter((i) => i.dish_id === dishId).reduce((sum, i) => sum + i.quantity, 0);

  return (
    <section className="slip" aria-label="Your order">
      <h2>{cart.restaurant_name}</h2>
      {cart.eta_minutes !== null && <p className="slip-eta">At your door in about {cart.eta_minutes} minutes</p>}
      <ul className="lines">
        {cart.items.map((item) => (
          <li key={`${item.dish_id}-${item.added_by}`}>
            <VegMark type={item.veg_type} />
            <div>
              <strong>{item.name}</strong>
              {item.added_by && <span className="by">for {item.added_by}</span>}
              <span className="amount">
                {item.added_by ? (
                  <span>{item.quantity} ordered</span>
                ) : (
                  <>
                    <button type="button" aria-label={`One less ${item.name}`} onClick={() => setQuantity(item.dish_id, perDish(item.dish_id) - 1)}>
                      −
                    </button>
                    <span aria-label="Quantity">{item.quantity}</span>
                    <button type="button" aria-label={`One more ${item.name}`} onClick={() => setQuantity(item.dish_id, perDish(item.dish_id) + 1)}>
                      +
                    </button>
                  </>
                )}
              </span>
            </div>
            <span className="price">{rupees(item.line_total)}</span>
          </li>
        ))}
      </ul>
      <p className="total">
        <span>Total</span>
        <strong>{rupees(cart.total)}</strong>
      </p>
      <p className="checked">Every dish passes your rules: {rules.join(", ")}.</p>
      {cart.warnings.map((w) => (
        <p key={w} className="warning">
          {w}
        </p>
      ))}
      {problem && (
        <p className="warning" role="alert">
          {problem}
        </p>
      )}
      <button type="button" className="primary" disabled={busy} onClick={() => onSay(awaitingYes ? "Yes" : "Place the order")}>
        {awaitingYes ? `Yes, order for ${rupees(cart.total)}` : "Review order"}
      </button>
      {invite ? (
        <p className="invite">
          Share this link — friends can add their own dishes: <a href={invite}>{invite.replace(/^https?:\/\//, "")}</a>
        </p>
      ) : (
        <button type="button" className="quiet" onClick={share}>
          Invite friends to add dishes <Bonus what="group orders" />
        </button>
      )}
    </section>
  );
}

function OrderSlip({ order, onDone }: { order: Order; onDone: () => void }) {
  const [problem, setProblem] = useState("");
  const at = new Map(order.timeline.map((e) => [e.status, e.at]));
  const finished = order.status === "DELIVERED" || order.status === "CANCELLED";
  const steps = order.status === "CANCELLED" ? [...STEPS.filter((s) => at.has(s)), "CANCELLED" as const] : STEPS;
  return (
    <section className="slip slip-order" aria-label="Your order">
      <h2>{order.restaurant_name}</h2>
      <p className="slip-eta" role="status">
        {finished ? STATUS_TEXT[order.status] : `About ${order.minutes_remaining} minutes to go`}
      </p>
      <ol className="steps">
        {steps.map((step) => (
          <li key={step} data-state={step === order.status ? "now" : at.has(step) ? "past" : "next"}>
            <span>{STATUS_TEXT[step]}</span>
            {at.has(step) && <time dateTime={at.get(step)}>{time(at.get(step)!)}</time>}
          </li>
        ))}
      </ol>
      <ul className="lines">
        {order.items.map((i) => (
          <li key={`${i.dish_id}-${i.added_by}`}>
            <span>{i.quantity} ×</span>
            <strong>{i.name}</strong>
            <span className="price">{rupees(i.quantity * i.unit_price)}</span>
          </li>
        ))}
      </ul>
      <p className="total">
        <span>Total</span>
        <strong>{rupees(order.total)}</strong>
      </p>
      <p className="checked">Delivering to {order.delivery_address}</p>
      {problem && (
        <p className="warning" role="alert">
          {problem}
        </p>
      )}
      {order.can_cancel && (
        <button
          type="button"
          className="quiet"
          onClick={() =>
            call("POST", `/orders/${order.order_id}/cancel`).catch((e: ApiError) => setProblem(e.message))
          }
        >
          Cancel order
        </button>
      )}
      {finished && (
        <button type="button" className="quiet" onClick={onDone}>
          Close
        </button>
      )}
    </section>
  );
}
