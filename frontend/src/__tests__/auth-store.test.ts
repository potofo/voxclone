import { afterEach, describe, expect, it } from 'vitest';

import {
  decodeAccessTokenPayload,
  useAuthStore,
  userFromJwtClaims,
} from '@/stores/auth';

afterEach(() => {
  useAuthStore.getState().clear();
});

describe('useAuthStore', () => {
  it('starts unauthenticated', () => {
    expect(useAuthStore.getState().isAuthenticated()).toBe(false);
  });

  it('marks authenticated when a valid token is set', () => {
    useAuthStore.getState().setSession({
      accessToken: 'tok',
      expiresIn: 3600,
      user: { id: 'u', email: 'a@x.com', name: 'A', roles: ['user'] },
    });
    expect(useAuthStore.getState().isAuthenticated()).toBe(true);
    expect(useAuthStore.getState().user?.email).toBe('a@x.com');
  });

  it('reports unauthenticated for an expired token', () => {
    useAuthStore.getState().setSession({
      accessToken: 'tok',
      expiresIn: -10,
      user: null,
    });
    expect(useAuthStore.getState().isAuthenticated()).toBe(false);
  });

  it('clear removes token and user', () => {
    useAuthStore.getState().setSession({ accessToken: 'tok', expiresIn: 60 });
    useAuthStore.getState().clear();
    const s = useAuthStore.getState();
    expect(s.accessToken).toBeNull();
    expect(s.user).toBeNull();
  });
});

describe('decodeAccessTokenPayload', () => {
  it('returns parsed JWT claims when shape is valid', () => {
    // header.payload.signature, where payload encodes {"sub":"u","email":"a@x.com","roles":["user"]}
    const payload = btoa(
      JSON.stringify({ sub: 'u', email: 'a@x.com', roles: ['user'] }),
    )
      .replace(/=+$/, '')
      .replace(/\+/g, '-')
      .replace(/\//g, '_');
    const token = `header.${payload}.sig`;
    const decoded = decodeAccessTokenPayload(token);
    expect(decoded).toEqual({ sub: 'u', email: 'a@x.com', roles: ['user'] });
  });

  it('returns null for a malformed token', () => {
    expect(decodeAccessTokenPayload('not-a-token')).toBeNull();
  });
});

describe('userFromJwtClaims', () => {
  it('maps known claims onto AuthUser', () => {
    const u = userFromJwtClaims({
      sub: 'u-1',
      email: 'a@x.com',
      name: 'Alice',
      roles: ['admin', 'user'],
      oid: 'oid-1',
    });
    expect(u).toEqual({
      id: 'u-1',
      email: 'a@x.com',
      name: 'Alice',
      roles: ['admin', 'user'],
      oid: 'oid-1',
    });
  });

  it('falls back to email when name is missing', () => {
    const u = userFromJwtClaims({ sub: 'u', email: 'a@x.com' });
    expect(u.name).toBe('a@x.com');
    expect(u.roles).toEqual([]);
  });
});
