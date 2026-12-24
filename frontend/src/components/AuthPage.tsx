import { type FormEvent, useState } from "react";

import { ApiError, login, signup } from "../api";
import { NO_PREFERENCES, PreferenceFields } from "./PreferenceFields";
import type { Preferences } from "../types";

interface Props {
  notice: string;
  onSignIn: (token: string) => void;
}

export function AuthPage({ notice, onSignIn }: Props) {
  const [isNew, setIsNew] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [preferences, setPreferences] = useState<Preferences>(NO_PREFERENCES);
  const [error, setError] = useState(notice);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { token } = isNew
        ? await signup({ email, password, ...preferences })
        : await login(email, password);
      onSignIn(token);
    } catch (problem) {
      if (!(problem instanceof ApiError)) throw problem;
      setError(problem.message);
      setBusy(false);
    }
  }

  return (
    <main className="auth">
      <section className="auth-pitch">
        <p className="brand">Twiggy Genie</p>
        <h1>Say what you’re hungry for.</h1>
        <p className="auth-example">
          “Something spicy under ₹300, here in 30 minutes, no peanuts.”
        </p>
        <p>
          Genie finds a dish that fits your diet and fills your tiffin. Nothing is ordered
          until you say yes.
        </p>
      </section>
      <form className="auth-form" onSubmit={submit}>
        <h2>{isNew ? "Create your account" : "Log in"}</h2>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <label className="field">
          Email
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="field">
          Password
          <input
            type="password"
            required
            minLength={isNew ? 8 : undefined}
            maxLength={128}
            autoComplete={isNew ? "new-password" : "current-password"}
            aria-describedby={isNew ? "password-hint" : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {isNew && (
          <p className="hint" id="password-hint">
            At least 8 characters.
          </p>
        )}
        {isNew && <PreferenceFields value={preferences} onChange={setPreferences} />}
        <button className="button-primary" disabled={busy}>
          {isNew ? "Create account" : "Log in"}
        </button>
        <p>
          {isNew ? "Already have an account? " : "New to Twiggy? "}
          <button
            type="button"
            className="button-link"
            onClick={() => {
              setIsNew(!isNew);
              setError("");
            }}
          >
            {isNew ? "Log in" : "Create an account"}
          </button>
        </p>
      </form>
    </main>
  );
}
