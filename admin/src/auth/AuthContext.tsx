import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { ApiRequestError, getAuthMe } from "../lib/api";
import { getOptionalSupabaseClient, getSupabaseClient } from "../lib/supabase";
import type { AuthMeResponse } from "../types/auth";

export interface AuthContextValue {
  session: Session | null;
  me: AuthMeResponse | null;
  loading: boolean;
  isOperationalAdmin: boolean;
  isSuperAdmin: boolean;
  isAdmin: boolean;
  denialReason: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  refreshMe: (sessionLogin?: boolean) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export interface DerivedAdminAuth {
  isOperationalAdmin: boolean;
  isSuperAdmin: boolean;
  isAdmin: boolean;
  denialReason: string | null;
}

/**
 * Computes admin authorization strictly from the backend `/api/v1/auth/me` payload
 * (PostgreSQL truth). Never reads Supabase JWT `user_metadata` or `app_metadata`.
 */
export function deriveAdminAuth(
  session: Session | null,
  me: AuthMeResponse | null,
  meError: unknown,
): DerivedAdminAuth {
  if (!session) {
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: null,
    };
  }

  if (meError) {
    if (meError instanceof ApiRequestError) {
      if (meError.code === "ACCOUNT_BANNED") {
        return {
          isOperationalAdmin: false,
          isSuperAdmin: false,
          isAdmin: false,
          denialReason: meError.message || "Your account is banned and cannot access the admin console.",
        };
      }
      if (meError.code === "ACCOUNT_RESTRICTED") {
        return {
          isOperationalAdmin: false,
          isSuperAdmin: false,
          isAdmin: false,
          denialReason:
            meError.message || "Your account is currently restricted and cannot access the admin console.",
        };
      }
      if (meError.status === 403) {
        return {
          isOperationalAdmin: false,
          isSuperAdmin: false,
          isAdmin: false,
          denialReason: meError.message || "Access denied by server.",
        };
      }
      return {
        isOperationalAdmin: false,
        isSuperAdmin: false,
        isAdmin: false,
        denialReason: `Could not verify admin permissions (${meError.code}): ${meError.message}`,
      };
    }

    const fallbackMsg = meError instanceof Error ? meError.message : "Unable to verify admin permissions.";
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: fallbackMsg,
    };
  }

  if (!me) {
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: "Unable to load account profile from server.",
    };
  }

  if (me.is_banned) {
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: "Your account is banned and cannot access the admin console.",
    };
  }

  if (me.is_restricted) {
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: "Your account is restricted and cannot access the admin console.",
    };
  }

  const isSuperAdmin = me.roles.includes("super_admin");
  const isOperationalAdmin = me.roles.includes("operational_admin");
  const isAdmin = isSuperAdmin || isOperationalAdmin;

  if (!isAdmin) {
    return {
      isOperationalAdmin: false,
      isSuperAdmin: false,
      isAdmin: false,
      denialReason: "Your account does not have an active admin role (Operational Admin or Super Admin required).",
    };
  }

  return {
    isOperationalAdmin,
    isSuperAdmin,
    isAdmin: true,
    denialReason: null,
  };
}

export interface AuthProviderProps {
  children: ReactNode;
  /** Optional override for unit tests to inject deterministic auth state directly. */
  value?: AuthContextValue;
  /** Optional dependency overrides for integration-style provider tests. */
  supabaseClient?: SupabaseClient | null;
  fetchMeImpl?: (token: string, sessionLogin?: boolean) => Promise<AuthMeResponse>;
}

export function AuthProvider({
  children,
  value,
  supabaseClient,
  fetchMeImpl = getAuthMe,
}: AuthProviderProps) {
  if (value) {
    return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
  }

  return (
    <RuntimeAuthProvider supabaseClient={supabaseClient} fetchMeImpl={fetchMeImpl}>
      {children}
    </RuntimeAuthProvider>
  );
}

function RuntimeAuthProvider({
  children,
  supabaseClient,
  fetchMeImpl,
}: {
  children: ReactNode;
  supabaseClient?: SupabaseClient | null;
  fetchMeImpl: (token: string, sessionLogin?: boolean) => Promise<AuthMeResponse>;
}) {
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<AuthMeResponse | null>(null);
  const [meError, setMeError] = useState<unknown>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const requestSeqRef = useRef(0);
  /** Access token for which `session_login=true` was already sent (dedupes signIn + SIGNED_IN event). */
  const loginLoggedTokenRef = useRef<string | null>(null);

  const client = supabaseClient !== undefined ? supabaseClient : getOptionalSupabaseClient();

  const loadMeForSession = useCallback(
    async (activeSession: Session | null, sessionLogin = false) => {
      if (sessionLogin && activeSession) {
        if (loginLoggedTokenRef.current === activeSession.access_token) return;
        loginLoggedTokenRef.current = activeSession.access_token;
      }

      const seq = ++requestSeqRef.current;

      if (!activeSession) {
        setMe(null);
        setMeError(null);
        setLoading(false);
        return;
      }

      setLoading(true);
      try {
        const profile = await fetchMeImpl(activeSession.access_token, sessionLogin);
        if (requestSeqRef.current !== seq) return;
        setMe(profile);
        setMeError(null);
      } catch (err) {
        if (requestSeqRef.current !== seq) return;
        if (sessionLogin) loginLoggedTokenRef.current = null;
        setMe(null);
        setMeError(err);
      } finally {
        if (requestSeqRef.current === seq) {
          setLoading(false);
        }
      }
    },
    [fetchMeImpl],
  );

  useEffect(() => {
    if (!client) {
      setSession(null);
      setMe(null);
      setMeError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;

    void client.auth.getSession().then(({ data, error }) => {
      if (cancelled) return;
      if (error) {
        setSession(null);
        setMe(null);
        setMeError(null);
        setLoading(false);
        return;
      }
      setSession(data.session);
      void loadMeForSession(data.session, false);
    });

    const {
      data: { subscription },
    } = client.auth.onAuthStateChange((event, nextSession) => {
      if (cancelled) return;
      setSession(nextSession);
      if (!nextSession) {
        requestSeqRef.current += 1;
        loginLoggedTokenRef.current = null;
        setMe(null);
        setMeError(null);
        setLoading(false);
        return;
      }
      if (event === "SIGNED_IN" || event === "TOKEN_REFRESHED" || event === "USER_UPDATED") {
        void loadMeForSession(nextSession, event === "SIGNED_IN");
      }
    });

    return () => {
      cancelled = true;
      subscription.unsubscribe();
    };
  }, [client, loadMeForSession]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const activeClient = client ?? getSupabaseClient();
      const { data, error } = await activeClient.auth.signInWithPassword({
        email: email.trim(),
        password,
      });
      if (error) {
        throw new Error(error.message);
      }
      setSession(data.session);
      await loadMeForSession(data.session, true);
    },
    [client, loadMeForSession],
  );

  const signOut = useCallback(async () => {
    requestSeqRef.current += 1;
    loginLoggedTokenRef.current = null;
    if (client) {
      await client.auth.signOut();
    }
    setSession(null);
    setMe(null);
    setMeError(null);
    setLoading(false);
  }, [client]);

  const refreshMe = useCallback(
    async (sessionLogin = false) => {
      await loadMeForSession(session, sessionLogin);
    },
    [loadMeForSession, session],
  );

  const derived = useMemo(() => deriveAdminAuth(session, me, meError), [session, me, meError]);

  const contextValue = useMemo<AuthContextValue>(
    () => ({
      session,
      me,
      loading,
      isOperationalAdmin: derived.isOperationalAdmin,
      isSuperAdmin: derived.isSuperAdmin,
      isAdmin: derived.isAdmin,
      denialReason: derived.denialReason,
      signIn,
      signOut,
      refreshMe,
    }),
    [session, me, loading, derived, signIn, signOut, refreshMe],
  );

  return <AuthContext.Provider value={contextValue}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider.");
  }
  return ctx;
}
