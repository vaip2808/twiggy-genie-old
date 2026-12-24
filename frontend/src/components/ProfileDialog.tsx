import { type FormEvent, useEffect, useRef, useState } from "react";

import { type Api, ApiError } from "../api";
import type { Preferences, Profile } from "../types";
import { PreferenceFields } from "./PreferenceFields";

interface Props {
  api: Api;
  onClose: () => void;
  onSaved: () => void;
  onSignedOut: (message?: string) => void;
}

export function ProfileDialog({ api, onClose, onSaved, onSignedOut }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    dialog.current?.showModal();
    api.profile().then(setProfile, (problem) => setError(problem.message));
  }, [api]);

  async function save(event: FormEvent) {
    event.preventDefault();
    const { address, city, diet, allergens, budget } = profile!;
    const changes: Preferences = { address, city, diet, allergens, budget };
    setBusy(true);
    try {
      await api.saveProfile(changes);
      onSaved();
      onClose();
    } catch (problem) {
      if (!(problem instanceof ApiError)) throw problem;
      setError(problem.message);
      setBusy(false);
    }
  }

  async function logOut() {
    await api.logout().catch(() => {}); // sign out here even if the server is away
    onSignedOut();
  }

  return (
    <dialog ref={dialog} className="dialog" aria-labelledby="profile-title" onClose={onClose}>
      <form onSubmit={save}>
        <header>
          <h2 id="profile-title">Your profile</h2>
          <button type="button" className="button-link" onClick={onClose}>
            Close
          </button>
        </header>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {profile && (
          <>
            {profile.email && <p>{profile.email}</p>}
            <PreferenceFields
              value={profile}
              onChange={(preferences) => setProfile({ ...profile, ...preferences })}
            />
            <footer>
              <button className="button-primary" disabled={busy}>
                Save changes
              </button>
              <button type="button" className="button-link" onClick={logOut}>
                Log out
              </button>
            </footer>
          </>
        )}
      </form>
    </dialog>
  );
}
