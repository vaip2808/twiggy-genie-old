import { ALLERGENS, CITIES, DIETS, type Diet, type Preferences } from "../types";

export const NO_PREFERENCES = {
  address: null,
  city: "",
  diet: "" as Diet, // chosen by the user: guessing a diet would be unsafe
  allergens: [],
  budget: null,
} satisfies Preferences;

interface Props {
  value: Preferences;
  onChange: (value: Preferences) => void;
}

/** Address, diet, allergies and budget: used at sign-up and in the profile. */
export function PreferenceFields({ value, onChange }: Props) {
  const set = (changes: Partial<Preferences>) => onChange({ ...value, ...changes });
  const toggle = (allergen: string) =>
    set({
      allergens: value.allergens.includes(allergen)
        ? value.allergens.filter((a) => a !== allergen)
        : [...value.allergens, allergen],
    });

  return (
    <>
      <fieldset>
        <legend>What do you eat?</legend>
        <div className="choices">
          {Object.entries(DIETS).map(([diet, label]) => (
            <label key={diet} className="choice">
              <input
                type="radio"
                name="diet"
                required
                checked={value.diet === diet}
                onChange={() => set({ diet: diet as Diet })}
              />
              <span className={`food-mark food-mark-${diet}`} aria-hidden="true" />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Any allergies?</legend>
        <div className="choices">
          {Object.entries(ALLERGENS).map(([allergen, label]) => (
            <label key={allergen} className="choice">
              <input
                type="checkbox"
                checked={value.allergens.includes(allergen)}
                onChange={() => toggle(allergen)}
              />
              {label}
            </label>
          ))}
        </div>
        <p className="hint">Dishes that contain these can't be added to your cart.</p>
      </fieldset>
      <div className="field-row">
        <label className="field">
          City
          <select required value={value.city} onChange={(e) => set({ city: e.target.value })}>
            <option value="" disabled>
              Choose a city
            </option>
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label className="field">
          Budget in ₹ (optional)
          <input
            type="number"
            inputMode="numeric"
            min={1}
            max={1000000}
            step={1}
            value={value.budget ?? ""}
            onChange={(e) => set({ budget: e.target.value ? Number(e.target.value) : null })}
          />
        </label>
      </div>
      <label className="field">
        Delivery address
        <textarea
          required
          rows={2}
          maxLength={500}
          autoComplete="street-address"
          value={value.address ?? ""}
          onChange={(e) => set({ address: e.target.value || null })}
        />
      </label>
    </>
  );
}
