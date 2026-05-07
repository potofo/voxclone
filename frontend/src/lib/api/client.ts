import axios, { AxiosError, type AxiosInstance, type AxiosRequestConfig } from 'axios';

import { useAuthStore } from '@/stores/auth';

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  code?: string;
  detail?: string;
  request_id?: string;
  [key: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: ProblemDetails;

  constructor(status: number, problem: ProblemDetails) {
    super(problem.detail || problem.title || `HTTP ${status}`);
    this.status = status;
    this.problem = problem;
    this.name = 'ApiError';
  }
}

interface CreateClientOptions {
  baseURL?: string;
  refreshHandler?: () => Promise<void>;
}

export function createApiClient(options: CreateClientOptions = {}): AxiosInstance {
  const baseURL =
    options.baseURL ??
    (import.meta.env.VITE_API_BASE_URL || '/api');

  const instance = axios.create({
    baseURL,
    withCredentials: true,
    headers: { Accept: 'application/json' },
  });

  // Outbound: attach the access token from the store.
  instance.interceptors.request.use((config) => {
    const token = useAuthStore.getState().accessToken;
    if (token) {
      config.headers.set?.('Authorization', `Bearer ${token}`);
    }
    return config;
  });

  // Inbound: convert RFC 7807 problem responses into ApiError; on 401 try one
  // refresh round-trip via the configured handler.
  let refreshing: Promise<void> | null = null;
  instance.interceptors.response.use(
    (resp) => resp,
    async (error: AxiosError<ProblemDetails>) => {
      const status = error.response?.status ?? 0;
      const problem: ProblemDetails = error.response?.data ?? {
        title: error.message,
      };

      const originalRequest = error.config as
        | (AxiosRequestConfig & { _retried?: boolean })
        | undefined;
      if (
        status === 401 &&
        options.refreshHandler &&
        originalRequest &&
        !originalRequest._retried
      ) {
        originalRequest._retried = true;
        try {
          refreshing ??= options.refreshHandler();
          await refreshing;
        } catch {
          refreshing = null;
          throw new ApiError(401, problem);
        } finally {
          refreshing = null;
        }
        return instance.request(originalRequest);
      }
      throw new ApiError(status, problem);
    },
  );

  return instance;
}

let _client: AxiosInstance | null = null;

export function apiClient(): AxiosInstance {
  if (_client === null) {
    _client = createApiClient({
      refreshHandler: async () => {
        // Lazy import to break the circular dep between auth + client.
        const { refreshAccessToken } = await import('./auth');
        await refreshAccessToken();
      },
    });
  }
  return _client;
}

export function resetApiClientForTests(): void {
  _client = null;
}
