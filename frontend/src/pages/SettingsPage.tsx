import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/Button';
import { useToastStore } from '@/components/ui/Toast';
import { useAuthStore } from '@/stores/auth';

export function SettingsPage() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const accessToken = useAuthStore((s) => s.accessToken);
  const pushToast = useToastStore((s) => s.push);
  const [reveal, setReveal] = useState(false);

  return (
    <section aria-labelledby="settings-heading" className="space-y-6 max-w-xl">
      <h1 id="settings-heading" className="text-2xl font-semibold">
        {t('settings.title')}
      </h1>

      <section
        aria-labelledby="user-info-heading"
        className="rounded border border-slate-200 bg-white p-4"
      >
        <h2 id="user-info-heading" className="text-lg font-semibold">
          {t('settings.userInfo')}
        </h2>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
          <dt className="text-slate-500">{t('settings.id')}</dt>
          <dd className="font-mono text-xs">{user?.id ?? '-'}</dd>
          <dt className="text-slate-500">{t('settings.email')}</dt>
          <dd>{user?.email ?? '-'}</dd>
          <dt className="text-slate-500">{t('settings.name')}</dt>
          <dd>{user?.name ?? '-'}</dd>
          <dt className="text-slate-500">{t('settings.roles')}</dt>
          <dd>{user?.roles?.join(', ') || '-'}</dd>
        </dl>
      </section>

      <section
        aria-labelledby="token-heading"
        className="rounded border border-slate-200 bg-white p-4"
      >
        <h2 id="token-heading" className="text-lg font-semibold">
          {t('settings.tokenSection')}
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          {t('settings.tokenHelp')}
        </p>
        <pre
          aria-label="access token"
          className="mt-3 max-h-32 overflow-auto rounded bg-slate-50 p-2 text-xs"
        >
          {accessToken
            ? reveal
              ? accessToken
              : `${accessToken.slice(0, 12)}…${accessToken.slice(-6)}`
            : '-'}
        </pre>
        <div className="mt-2 flex gap-2">
          <Button
            variant="secondary"
            onClick={() => setReveal((r) => !r)}
            disabled={!accessToken}
          >
            {reveal ? '••••' : '👁'}
          </Button>
          <Button
            disabled={!accessToken}
            onClick={async () => {
              if (!accessToken) return;
              try {
                await navigator.clipboard.writeText(accessToken);
                pushToast({ type: 'success', message: t('settings.copied') });
              } catch {
                pushToast({ type: 'error', message: t('common.error') });
              }
            }}
          >
            {t('settings.copy')}
          </Button>
        </div>
      </section>
    </section>
  );
}
