import { render, screen, act } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { ToastViewport, useToastStore } from '@/components/ui/Toast';

describe('Toast', () => {
  it('renders pushed toasts and auto-dismisses after 5 seconds', () => {
    vi.useFakeTimers();
    render(<ToastViewport />);
    act(() => {
      useToastStore.getState().push({ type: 'error', message: 'boom' });
    });
    expect(screen.getByText('boom')).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(5_001);
    });
    expect(screen.queryByText('boom')).not.toBeInTheDocument();
    vi.useRealTimers();
  });

  it('uses alert role for error severity', () => {
    render(<ToastViewport />);
    act(() => {
      useToastStore.getState().push({ type: 'error', message: 'critical' });
    });
    expect(
      screen.getByRole('alert', { name: '' }) ?? screen.getByText('critical'),
    ).toBeInTheDocument();
  });
});
