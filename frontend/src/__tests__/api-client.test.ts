import MockAdapter from 'axios-mock-adapter';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError, createApiClient } from '@/lib/api/client';
import { useAuthStore } from '@/stores/auth';

describe('createApiClient', () => {
  beforeEach(() => {
    useAuthStore.getState().clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('attaches Bearer token when one is present in the auth store', async () => {
    const client = createApiClient({ baseURL: 'http://test/api' });
    const mock = new MockAdapter(client);
    useAuthStore
      .getState()
      .setSession({ accessToken: 'access-1', expiresIn: 3600 });
    mock.onGet('/voices/profiles').reply((config) => {
      expect(config.headers?.Authorization).toBe('Bearer access-1');
      return [200, []];
    });
    await client.get('/voices/profiles');
  });

  it('omits Authorization when no token is set', async () => {
    const client = createApiClient({ baseURL: 'http://test/api' });
    const mock = new MockAdapter(client);
    mock.onGet('/voices/profiles').reply((config) => {
      expect(config.headers?.Authorization).toBeUndefined();
      return [200, []];
    });
    await client.get('/voices/profiles');
  });

  it('wraps RFC 7807 problem responses as ApiError', async () => {
    const client = createApiClient({ baseURL: 'http://test/api' });
    const mock = new MockAdapter(client);
    mock.onGet('/voices/profiles/x').reply(404, {
      type: 'https://example/errors/NOT_FOUND',
      title: 'Not found',
      status: 404,
      code: 'NOT_FOUND',
      detail: 'profile not found',
      request_id: 'rid-1',
    });
    await expect(client.get('/voices/profiles/x')).rejects.toMatchObject({
      status: 404,
      problem: { code: 'NOT_FOUND' },
    });
  });

  it('refreshes once on 401 and retries the original request', async () => {
    const refreshHandler = vi.fn(async () => {
      useAuthStore
        .getState()
        .setSession({ accessToken: 'fresh', expiresIn: 60 });
    });
    const client = createApiClient({
      baseURL: 'http://test/api',
      refreshHandler,
    });
    const mock = new MockAdapter(client);
    let calls = 0;
    mock.onGet('/voices/profiles').reply(() => {
      calls += 1;
      if (calls === 1) {
        return [401, { code: 'UNAUTHORIZED', detail: 'expired' }];
      }
      return [200, ['ok']];
    });
    const response = await client.get('/voices/profiles');
    expect(refreshHandler).toHaveBeenCalledOnce();
    expect(response.data).toEqual(['ok']);
    expect(useAuthStore.getState().accessToken).toBe('fresh');
  });

  it('does not loop refresh attempts', async () => {
    const refreshHandler = vi.fn(async () => {
      // Refresh is allowed to complete but the upstream still 401s.
    });
    const client = createApiClient({
      baseURL: 'http://test/api',
      refreshHandler,
    });
    const mock = new MockAdapter(client);
    mock.onGet('/x').reply(401, { code: 'UNAUTHORIZED' });
    await expect(client.get('/x')).rejects.toBeInstanceOf(ApiError);
    expect(refreshHandler).toHaveBeenCalledOnce();
  });
});
