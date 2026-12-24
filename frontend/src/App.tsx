import { useCallback, useMemo, useState } from "react";

import { createApi } from "./api";
import { AuthPage } from "./components/AuthPage";
import { Home } from "./components/Home";

const KEY = "twiggy-token";

export function App() {
  const [token, setToken] = useState(() => localStorage.getItem(KEY));
  const [notice, setNotice] = useState("");
  const api = useMemo(() => (token ? createApi(token) : null), [token]);

  const signIn = (newToken: string) => {
    localStorage.setItem(KEY, newToken);
    setNotice("");
    setToken(newToken);
  };
  const signOut = useCallback((message = "") => {
    localStorage.removeItem(KEY);
    setNotice(message);
    setToken(null);
  }, []);

  if (!api) return <AuthPage notice={notice} onSignIn={signIn} />;
  return <Home key={token} api={api} onSignedOut={signOut} />;
}
