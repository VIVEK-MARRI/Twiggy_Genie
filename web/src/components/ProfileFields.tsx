import type { Diet } from "../api";

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const DIETS: { value: Diet; label: string; food: string }[] = [
  { value: "veg", label: "vegetarian", food: "vegetarian" },
  { value: "jain", label: "Jain", food: "Jain" },
  { value: "eggetarian", label: "vegetarian and egg", food: "vegetarian and egg" },
  { value: "nonveg", label: "everything", food: "any kind of" },
];
export const ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "egg", "fish", "soy", "shellfish"];

export const plain = (allergen: string) => allergen.replaceAll("_", " ");

/** Tap to toggle. Allergies the user typed earlier and that are not in the list stay visible. */
export function AllergenPicker({ value, onChange }: { value: string[]; onChange: (next: string[]) => void }) {
  const all = [...ALLERGENS, ...value.filter((a) => !ALLERGENS.includes(a))];
  return (
    <fieldset className="picker">
      <legend>Always leave out</legend>
      {all.map((allergen) => {
        const on = value.includes(allergen);
        return (
          <button
            key={allergen}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? value.filter((a) => a !== allergen) : [...value, allergen])}
          >
            {plain(allergen)}
          </button>
        );
      })}
    </fieldset>
  );
}
