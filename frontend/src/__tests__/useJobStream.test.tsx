import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { useJobStream } from '@/hooks/useJobStream';

class FakeEventSource {
  url: string;
  readyState = 0;
  static instances: FakeEventSource[] = [];
  private listeners: Record<string, EventListener[]> = {};

  constructor(url: string) {
    this.url = url;
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, fn: EventListener) {
    (this.listeners[type] ??= []).push(fn);
  }

  removeEventListener(type: string, fn: EventListener) {
    this.listeners[type] = (this.listeners[type] ?? []).filter((f) => f !== fn);
  }

  emit(type: string, payload: unknown) {
    const event = new MessageEvent(type, { data: JSON.stringify(payload) });
    for (const fn of this.listeners[type] ?? []) fn(event);
  }

  close() {
    this.readyState = 2;
  }
}

describe('useJobStream', () => {
  it('collects status events and exposes the latest status', () => {
    const { result } = renderHook(() =>
      useJobStream('job_1', {
        baseURL: '/api',
        factory: FakeEventSource as unknown as typeof EventSource,
      }),
    );
    const source = FakeEventSource.instances.at(-1)!;
    act(() =>
      source.emit('status', { job_id: 'job_1', status: 'running' }),
    );
    expect(result.current.latestStatus).toBe('running');
    expect(result.current.events).toHaveLength(1);
  });

  it('marks done and closes the source on a "done" event', () => {
    const { result } = renderHook(() =>
      useJobStream('job_2', {
        baseURL: '/api',
        factory: FakeEventSource as unknown as typeof EventSource,
      }),
    );
    const source = FakeEventSource.instances.at(-1)!;
    act(() =>
      source.emit('done', { job_id: 'job_2', result: { x: 1 } }),
    );
    expect(result.current.done).toBe(true);
    expect(source.readyState).toBe(2);
  });

  it('does not connect when jobId is null', () => {
    FakeEventSource.instances.length = 0;
    renderHook(() =>
      useJobStream(null, {
        baseURL: '/api',
        factory: FakeEventSource as unknown as typeof EventSource,
      }),
    );
    expect(FakeEventSource.instances).toHaveLength(0);
  });
});
