import { useNavigate } from "react-router";
import { Icon } from "./Icon";

interface BackButtonProps {
  /** Where to go when this tab has no earlier page inside Twiggy. */
  fallback?: string;
  label?: string;
}

function hasPreviousPage(): boolean {
  const state = window.history.state as { idx?: unknown } | null;
  return typeof state?.idx === "number" && state.idx > 0;
}

/** Returns to the previous page, or to a sensible parent when opened from a direct link. */
export function BackButton({ fallback = "/", label = "Back" }: BackButtonProps) {
  const navigate = useNavigate();
  const goBack = () => {
    if (hasPreviousPage()) navigate(-1);
    else navigate(fallback, { replace: true });
  };
  return (
    <button type="button" className="back-button" onClick={goBack} aria-label={label === "Back" ? "Go back" : label} title={label}>
      <Icon name="back" />
      <span>{label}</span>
    </button>
  );
}
