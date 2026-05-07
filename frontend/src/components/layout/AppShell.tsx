import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/Button';
import { signOut } from '@/lib/api/auth';
import { cn } from '@/lib/utils';
import { useAuthStore } from '@/stores/auth';
import { useRouterStore, type AppRoute } from '@/stores/router';

export interface AppShellProps {
  children: ReactNode;
}

const LANGUAGES = ['ja', 'en'] as const;

interface NavLink {
  route: AppRoute;
  labelKey:
    | 'nav.dashboard'
    | 'nav.profiles'
    | 'nav.synthesize'
    | 'nav.clone'
    | 'nav.jobs'
    | 'nav.settings';
}

const NAV_LINKS: readonly NavLink[] = [
  { route: { name: 'dashboard' }, labelKey: 'nav.dashboard' },
  { route: { name: 'profiles' }, labelKey: 'nav.profiles' },
  { route: { name: 'synthesize' }, labelKey: 'nav.synthesize' },
  { route: { name: 'clone' }, labelKey: 'nav.clone' },
  { route: { name: 'jobs' }, labelKey: 'nav.jobs' },
  { route: { name: 'settings' }, labelKey: 'nav.settings' },
];

export function AppShell({ children }: AppShellProps) {
  const { t, i18n } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const navigate = useRouterStore((s) => s.navigate);
  const currentRoute = useRouterStore((s) => s.route);

  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:rounded focus:bg-white focus:px-3 focus:py-1 focus:text-sm focus:shadow"
      >
        Skip to main content
      </a>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-3 desktop:px-8">
        <button
          type="button"
          onClick={() => navigate({ name: 'dashboard' })}
          className="text-lg font-semibold focus-visible:underline"
        >
          {t('common.appName')}
        </button>
        <div className="flex items-center gap-3">
          <label className="text-sm text-slate-600">
            <span className="sr-only">{t('common.language')}</span>
            <select
              aria-label={t('common.language') ?? 'Language'}
              value={i18n.resolvedLanguage}
              onChange={(event) => {
                void i18n.changeLanguage(event.target.value);
              }}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
            >
              {LANGUAGES.map((lng) => (
                <option key={lng} value={lng}>
                  {t(lng === 'ja' ? 'common.japanese' : 'common.english')}
                </option>
              ))}
            </select>
          </label>
          {user ? (
            <>
              <span className="text-sm text-slate-600" data-testid="user-email">
                {user.email}
              </span>
              <Button
                variant="secondary"
                onClick={() => {
                  void signOut().then(() => navigate({ name: 'signin' }));
                }}
              >
                {t('common.signOut')}
              </Button>
            </>
          ) : null}
        </div>
      </header>
      <div className="flex flex-1 flex-col tablet:flex-row">
        <nav
          aria-label="primary"
          className="border-b border-slate-200 bg-white tablet:w-56 tablet:border-b-0 tablet:border-r"
        >
          <ul className="flex flex-row tablet:flex-col">
            {NAV_LINKS.map((link) => {
              const active = link.route.name === currentRoute.name;
              return (
                <li key={link.route.name}>
                  <button
                    type="button"
                    onClick={() => navigate(link.route)}
                    className={cn(
                      'block w-full px-4 py-3 text-left text-sm hover:bg-slate-100 focus-visible:bg-slate-100',
                      active && 'bg-brand/10 font-semibold text-brand-dark',
                    )}
                  >
                    {t(link.labelKey)}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>
        <main
          id="main-content"
          tabIndex={-1}
          className="flex-1 px-4 py-6 desktop:px-8"
        >
          {children}
        </main>
      </div>
    </div>
  );
}
