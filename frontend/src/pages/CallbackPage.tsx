import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { refreshAccessToken } from '@/lib/api/auth';

export interface CallbackPageProps {
  /** Invoked after the access token has been refreshed and stored. */
  onAuthenticated: (redirectTo?: string | null) => void;
  /** Invoked when the refresh round-trip fails. */
  onError?: (message: string) => void;
}

/**
 * Lands at ``/auth/callback`` after the backend has set the refresh cookie.
 *
 * The component immediately calls ``/auth/refresh`` to obtain an access token
 * and then hands control back to the application via {@link onAuthenticated}.
 */
export function CallbackPage({ onAuthenticated, onError }: CallbackPageProps) {
  const { t } = useTranslation();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        await refreshAccessToken();
        if (cancelled) return;
        const next = new URL(window.location.href).searchParams.get('next');
        onAuthenticated(next);
      } catch (err) {
        if (cancelled) return;
        const message =
          err instanceof Error ? err.message : t('auth.callbackError');
        setError(message);
        onError?.(message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [onAuthenticated, onError, t]);

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex min-h-screen items-center justify-center px-4 text-center"
    >
      {error == null ? (
        <p className="text-sm text-slate-600">{t('auth.checkingSession')}</p>
      ) : (
        <p className="text-sm text-red-600">{error}</p>
      )}
    </div>
  );
}
