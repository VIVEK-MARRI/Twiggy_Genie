import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { ApiError, call, type Profile, SIGNED_OUT } from "./api";
import { BackButton } from "./components/BackButton";
import { Wordmark } from "./components/Wordmark";
import { ChatPage } from "./pages/ChatPage";
import { ConnectPage } from "./pages/ConnectPage";
import { GroupPage } from "./pages/GroupPage";
import { LandingPage } from "./pages/LandingPage";
import { OrdersPage } from "./pages/OrdersPage";
import { ProfilePage } from "./pages/ProfilePage";
import { type Intent, WelcomePage } from "./pages/WelcomePage";

export const CHAT_KEY = "twiggy-chat";

export function App() {
  const [profile, setProfile] = useState<Profile | null | undefined>(undefined);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    call<Profile>("GET", "/profile").then(setProfile, (error: ApiError) => {
      if (error.status !== 401) setProblem(error.message);
      setProfile(null);
    });
    // A login that ran out in the middle of a visit leads back to the landing page, like logging out.
    const signedOut = () => setProfile((now) => (now ? null : now));
    window.addEventListener(SIGNED_OUT, signedOut);
    return () => window.removeEventListener(SIGNED_OUT, signedOut);
  }, []);

  return (
    <Routes>
      <Route path="/g/:code" element={<GroupPage />} />
      <Route
        path="*"
        element={
          profile === undefined ? (
            <p className="loading" role="status">
              Setting the table…
            </p>
          ) : profile === null ? (
            <SignedOut problem={problem} onReady={setProfile} />
          ) : (
            <SignedIn profile={profile} onProfile={setProfile} />
          )
        }
      />
    </Routes>
  );
}

function SignedOut({ problem, onReady }: { problem: string; onReady: (profile: Profile) => void }) {
  return (
    <Routes>
      <Route path="/" element={<LandingPage problem={problem} />} />
      <Route path="/start" element={<WelcomePage mode="try" onReady={onReady} />} />
      <Route path="/signup" element={<WelcomePage mode="signup" onReady={onReady} />} />
      <Route path="/login" element={<WelcomePage mode="login" onReady={onReady} />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

/** After signing in, carry on with what the visitor was about to do. */
function CarryOn() {
  const intent = useLocation().state as Intent | null;
  return <Navigate to={intent?.next ?? "/"} replace state={intent?.say ? { say: intent.say } : null} />;
}

function SignedIn({ profile, onProfile }: { profile: Profile; onProfile: (p: Profile | null) => void }) {
  const navigate = useNavigate();
  const location = useLocation();
  const isHome = location.pathname === "/";
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const logout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError("");
    try {
      await call("POST", "/auth/logout");
    } catch (error) {
      setLogoutError(error instanceof ApiError ? error.message : "We couldn’t log you out. Try again.");
      setLoggingOut(false);
      return;
    }
    sessionStorage.removeItem(CHAT_KEY);
    navigate("/", { replace: true });
    onProfile(null);
    window.scrollTo(0, 0);
  };
  return (
    <div className="app">
      <header className="bar bar-app">
        <div className="bar-left">
          {!isHome && <BackButton fallback="/" />}
          <Link to="/" aria-label="TwiggyGenie home" className="bar-brand">
            <Wordmark />
          </Link>
        </div>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Chat
          </NavLink>
          <NavLink to="/orders">Orders</NavLink>
          <NavLink to="/connect">Connect</NavLink>
          <NavLink to="/profile">Profile</NavLink>
        </nav>
        <div className="bar-actions">
          <button type="button" className="bar-logout" onClick={logout} disabled={loggingOut}>
            {loggingOut ? "Logging out…" : "Log out"}
          </button>
        </div>
      </header>
      {logoutError && <p className="warning" role="alert">{logoutError}</p>}
      <Routes>
        <Route path="/" element={<ChatPage key={profile.id} profile={profile} />} />
        <Route path="/orders" element={<OrdersPage />} />
        <Route path="/connect" element={<ConnectPage />} />
        <Route path="/profile" element={<ProfilePage profile={profile} onSaved={onProfile} onLogout={logout} />} />
        {["/start", "/signup", "/login"].map((path) => (
          <Route key={path} path={path} element={<CarryOn />} />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
