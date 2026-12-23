import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { type ApiError, call, type Order, rupees } from "../api";
import { STATUS_TEXT } from "../chat";

export function OrdersPage() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [problem, setProblem] = useState("");
  const navigate = useNavigate();
  useEffect(() => {
    call<{ orders: Order[] }>("GET", "/orders?limit=30").then((r) => setOrders(r.orders), (e: ApiError) => setProblem(e.message));
  }, []);
  return (
    <main className="page">
      <h1>Your orders</h1>
      {problem && <p className="warning">{problem}</p>}
      {!orders && !problem && <p role="status">Loading orders…</p>}
      {orders?.length === 0 && (
        <p>
          Nothing ordered yet. <Link to="/">Ask Genie for something</Link>.
        </p>
      )}
      <ul className="orders">
        {orders?.map((order) => (
          <li key={order.order_id}>
            <div>
              <h2>{order.restaurant_name}</h2>
              <p>{order.items.map((i) => `${i.quantity} × ${i.name}`).join(", ")}</p>
              <p className="muted">
                {new Date(order.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}, {STATUS_TEXT[order.status].toLowerCase()}
              </p>
            </div>
            <div>
              <strong>{rupees(order.total)}</strong>
              <button
                type="button"
                className="quiet"
                onClick={() =>
                  navigate("/", { state: { say: `Order again from ${order.restaurant_name}: ${order.items.map((i) => `${i.quantity} ${i.name}`).join(", ")}` } })
                }
              >
                Order again
              </button>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}
