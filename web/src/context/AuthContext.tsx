import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { portalApi, PortalUser } from "../lib/api";

interface AuthContextValue {
  user: PortalUser | null;
  csrfToken: string | null;
  loading: boolean;
  refresh: () => Promise<void>;
  setSession: (user: PortalUser, csrfToken: string) => void;
  clearSession: () => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<PortalUser | null>(null);
  const [csrfToken, setCsrfToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const res = await portalApi.me();
      if (res.authenticated && res.user) {
        setUser(res.user);
        setCsrfToken(res.csrf_token);
      } else {
        setUser(null);
        setCsrfToken(null);
      }
    } catch {
      setUser(null);
      setCsrfToken(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const setSession = useCallback((nextUser: PortalUser, nextCsrf: string) => {
    setUser(nextUser);
    setCsrfToken(nextCsrf);
    setLoading(false);
  }, []);

  const clearSession = useCallback(() => {
    setUser(null);
    setCsrfToken(null);
  }, []);

  const logout = useCallback(async () => {
    if (csrfToken) {
      try {
        await portalApi.logout(csrfToken);
      } catch {
        // Clear local state regardless
      }
    }
    setUser(null);
    setCsrfToken(null);
  }, [csrfToken]);

  return (
    <AuthContext.Provider value={{ user, csrfToken, loading, refresh, setSession, clearSession, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
