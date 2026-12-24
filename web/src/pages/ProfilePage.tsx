import { type FormEvent, useState } from "react";
import { ApiError, call, type Diet, type Profile } from "../api";
import { AllergenPicker, CITIES, DIETS } from "../components/ProfileFields";
import { Field } from "./WelcomePage";

export function ProfilePage({ profile, onSaved, onLogout }: { profile: Profile; onSaved: (p: Profile) => void; onLogout: () => void }) {
  const [allergens, setAllergens] = useState(profile.allergens);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      onSaved(
        await call<Profile>("PATCH", "/profile", {
          name: form.get("name"),
          address: form.get("address"),
          city: form.get("city"),
          diet: form.get("diet") as Diet,
          allergens,
          default_budget: Number(form.get("budget")) || null,
        }),
      );
      setFailed(false);
      setMessage("Profile saved. Genie will follow these rules from your next message.");
    } catch (e) {
      setFailed(true);
      setMessage(e instanceof ApiError ? e.message : "That didn’t save. Try again.");
    }
  };

  return (
    <main className="page page-profile">
      <h1>Your profile</h1>
      <p>These rules guide every dish Genie suggests — here and in any connected AI assistant.</p>
      <form className="card" onSubmit={save}>
        <div className="fields">
          <Field label="Name" name="name" defaultValue={profile.name} />
          <Field label="Delivery address" name="address" defaultValue={profile.address} minLength={3} />
          <label className="field">
            <span>City</span>
            <select name="city" defaultValue={profile.city}>
              {CITIES.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>I eat</span>
            <select name="diet" defaultValue={profile.diet}>
              {DIETS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
          <Field label="Usual budget in rupees" name="budget" inputMode="numeric" pattern="[0-9]*" required={false} defaultValue={profile.default_budget ?? ""} />
        </div>
        <AllergenPicker value={allergens} onChange={setAllergens} />
        {message && (
          <p className={failed ? "warning" : "success"} role="status">
            {message}
          </p>
        )}
        <div className="actions">
          <button className="primary">Save profile</button>
          <button type="button" className="quiet" onClick={onLogout}>
            Log out
          </button>
        </div>
      </form>
    </main>
  );
}
