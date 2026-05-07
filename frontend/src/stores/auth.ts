import { create } from 'zustand';

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  roles: readonly string[];
  oid?: string | undefined;
}

export interface AuthState {
  accessToken: string | null;
  expiresAt: number | null; // epoch seconds
  user: AuthUser | null;
  setSession: (input: {
    accessToken: string;
    expiresIn: number; // seconds until expiry
    user?: AuthUser | null;
  }) => void;
  clear: () => void;
  isAuthenticated: () => boolean;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  accessToken: null,
  expiresAt: null,
  user: null,
  setSession: ({ accessToken, expiresIn, user }) =>
    set({
      accessToken,
      expiresAt: Math.floor(Date.now() / 1000) + expiresIn,
      user: user ?? get().user ?? null,
    }),
  clear: () => set({ accessToken: null, expiresAt: null, user: null }),
  isAuthenticated: () => {
    const { accessToken, expiresAt } = get();
    if (!accessToken || expiresAt == null) return false;
    return expiresAt > Math.floor(Date.now() / 1000);
  },
}));

/**
 * JWT-payload helper (no signature validation — the server already vouched
 * for the token).  Used to populate {@link AuthUser} immediately after
 * `/auth/oidc/callback` so the UI can render personalised copy without an
 * extra round trip.
 */
export function decodeAccessTokenPayload(token: string): Record<string, unknown> | null {
  try {
    const segments = token.split('.');
    if (segments.length < 2) return null;
    const payload = segments[1] ?? '';
    if (!payload) return null;
    const padded = payload + '='.repeat((4 - (payload.length % 4)) % 4);
    const base64 = padded.replace(/-/g, '+').replace(/_/g, '/');
    return JSON.parse(atob(base64)) as Record<string, unknown>;
  } catch {
    return null;
  }
}

export function userFromJwtClaims(claims: Record<string, unknown>): AuthUser {
  return {
    id: String(claims.sub ?? ''),
    email: String(claims.email ?? ''),
    name: String(claims.name ?? claims.email ?? ''),
    roles: Array.isArray(claims.roles)
      ? (claims.roles.filter((r) => typeof r === 'string') as string[])
      : [],
    oid: typeof claims.oid === 'string' ? claims.oid : undefined,
  };
}
