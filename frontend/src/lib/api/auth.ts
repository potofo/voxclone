import { apiClient } from './client';
import {
  decodeAccessTokenPayload,
  useAuthStore,
  userFromJwtClaims,
} from '@/stores/auth';

export interface OidcCallbackResponse {
  access_token: string;
  expires_in: number;
  token_type: 'Bearer';
  redirect_target?: string;
}

export interface RefreshResponse {
  access_token: string;
  expires_in: number;
  token_type: 'Bearer';
}

/**
 * Exchange the current refresh cookie for a new access token (Requirement 7.4).
 *
 * Updates the Zustand auth store as a side effect so the surrounding
 * components see the new session immediately.
 */
export async function refreshAccessToken(): Promise<RefreshResponse> {
  const response = await apiClient().post<RefreshResponse>('/auth/refresh');
  const { access_token, expires_in } = response.data;
  const claims = decodeAccessTokenPayload(access_token);
  useAuthStore.getState().setSession({
    accessToken: access_token,
    expiresIn: expires_in,
    user: claims ? userFromJwtClaims(claims) : null,
  });
  return response.data;
}

/**
 * Begin the OIDC authorization code flow.  Performs a full-page redirect to
 * the backend, which in turn redirects to Entra ID.  When the user returns to
 * `/auth/oidc/callback?code=...&state=...`, the backend completes the
 * exchange and serves a JSON payload containing the new access token.
 */
export function beginOidcLogin(redirectTarget?: string): void {
  const url = new URL(`${window.location.origin}/api/auth/oidc/login`);
  if (redirectTarget) url.searchParams.set('next', redirectTarget);
  window.location.assign(url.toString());
}

export async function signOut(): Promise<void> {
  try {
    await apiClient().post('/auth/oidc/logout');
  } finally {
    useAuthStore.getState().clear();
  }
}
