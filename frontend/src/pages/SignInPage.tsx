import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/Button';
import { beginOidcLogin } from '@/lib/api/auth';

export interface SignInPageProps {
  onLogin?: () => void;
}

export function SignInPage({ onLogin }: SignInPageProps) {
  const { t } = useTranslation();

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-50 to-slate-100 px-4">
      <section
        aria-labelledby="signin-heading"
        className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm"
      >
        <h1 id="signin-heading" className="text-xl font-semibold">
          {t('auth.title')}
        </h1>
        <p className="mt-3 text-sm text-slate-600">{t('auth.tagline')}</p>
        <div className="mt-6">
          <Button
            type="button"
            onClick={() => (onLogin ? onLogin() : beginOidcLogin())}
            className="w-full"
          >
            {t('auth.signInWithEntra')}
          </Button>
        </div>
      </section>
    </div>
  );
}
