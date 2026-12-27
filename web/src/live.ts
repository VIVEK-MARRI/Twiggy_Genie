/** The cart and orders, kept in step with the server. Changes made in Claude Desktop show up here too. */
import { useEffect, useRef, useState } from "react";
import { call, type Cart, type Order } from "./api";

const FINISHED = ["DELIVERED", "CANCELLED"];

export function useLive(onStatus: (order: Order) => void) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const notify = useRef(onStatus);
  notify.current = onStatus;

  useEffect(() => {
    let closed = false;
    const refresh = () => {
      // Also runs after a reconnect, so nothing missed while offline stays missing.
      call<Cart>("GET", "/cart").then((c) => !closed && setCart(c), () => undefined);
      call<{ orders: Order[] }>("GET", "/orders?limit=1").then(({ orders }) => {
        const latest = orders[0];
        if (!closed && latest && !FINISHED.includes(latest.status)) setOrder(latest);
      }, () => undefined);
    };
    const source = new EventSource("/api/events");
    source.onopen = refresh;
    // The stream may never open (too many tabs, a proxy, signed out); the slip must still show.
    refresh();
    source.addEventListener("cart", (event) => setCart(JSON.parse(event.data)));
    source.addEventListener("order", (event) => {
      const next: Order = JSON.parse(event.data);
      setOrder(next);
      if (next.status !== "PLACED") notify.current(next);
    });
    return () => {
      closed = true;
      source.close();
    };
  }, []);

  return { cart, setCart, order, dismissOrder: () => setOrder(null) };
}
