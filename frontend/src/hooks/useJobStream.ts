import { useEffect, useRef, useState } from 'react';

import { useAuthStore } from '@/stores/auth';

export interface JobStreamEvent<T = unknown> {
  type: 'status' | 'done' | 'error';
  data: T;
}

export interface JobStreamOptions {
  /** Override base URL (defaults to `/api`).  Used by tests. */
  baseURL?: string;
  /** Custom EventSource factory (used by tests to inject a fake). */
  factory?: typeof EventSource;
  /** Disable connection (e.g. when no jobId is selected). */
  enabled?: boolean;
}

/**
 * Subscribe to a job's SSE event stream (Requirements 6.3, 11.4).
 *
 * The hook manages a single ``EventSource`` connection that closes on
 * unmount. ``done`` and ``error`` events terminate the stream as the
 * server stops sending after either of those.
 */
export function useJobStream(jobId: string | null, options: JobStreamOptions = {}) {
  const { baseURL = '/api', factory, enabled = true } = options;
  const [events, setEvents] = useState<JobStreamEvent[]>([]);
  const [latestStatus, setLatestStatus] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [streamError, setStreamError] = useState<unknown>(null);
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!enabled || !jobId) {
      return undefined;
    }
    const Ctor = factory ?? (typeof EventSource !== 'undefined' ? EventSource : null);
    if (!Ctor) return undefined;

    const accessToken = useAuthStore.getState().accessToken;
    const url = new URL(`${baseURL}/jobs/${jobId}/stream`, window.location.origin);
    if (accessToken) url.searchParams.set('access_token', accessToken);

    const source = new Ctor(url.toString(), { withCredentials: true });
    sourceRef.current = source;

    setEvents([]);
    setDone(false);
    setStreamError(null);

    const consume = (type: JobStreamEvent['type']) =>
      (event: MessageEvent) => {
        const parsed = (() => {
          try {
            return JSON.parse(event.data);
          } catch {
            return event.data;
          }
        })();
        setEvents((prev) => [...prev, { type, data: parsed }]);
        if (type === 'status' && typeof parsed === 'object' && parsed && 'status' in parsed) {
          setLatestStatus((parsed as { status: string }).status);
        }
        if (type === 'done' || type === 'error') {
          setDone(true);
          source.close();
        }
      };

    source.addEventListener('status', consume('status') as EventListener);
    source.addEventListener('done', consume('done') as EventListener);
    source.addEventListener('error', ((event: Event) => {
      // EventSource also fires generic ``error`` events on connection loss.
      if (event instanceof MessageEvent) {
        consume('error')(event);
      } else {
        setStreamError(event);
      }
    }) as EventListener);

    return () => {
      source.close();
      sourceRef.current = null;
    };
  }, [jobId, baseURL, factory, enabled]);

  return { events, latestStatus, done, error: streamError };
}
