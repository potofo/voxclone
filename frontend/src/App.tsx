import { useEffect } from 'react';

import { AppShell } from '@/components/layout/AppShell';
import { CallbackPage } from '@/pages/CallbackPage';
import { ClonePage } from '@/pages/ClonePage';
import { DashboardPage } from '@/pages/DashboardPage';
import { JobDetailPage } from '@/pages/JobDetailPage';
import { JobListPage } from '@/pages/JobListPage';
import { ProfileCreatePage } from '@/pages/ProfileCreatePage';
import { ProfileListPage } from '@/pages/ProfileListPage';
import { ProfileUploadPage } from '@/pages/ProfileUploadPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { SignInPage } from '@/pages/SignInPage';
import { SynthesizePage } from '@/pages/SynthesizePage';
import { useAuthStore } from '@/stores/auth';
import { useRouterStore } from '@/stores/router';

function PlaceholderPage({ titleKey }: { titleKey: string }) {
  return (
    <section className="space-y-2">
      <h1 className="text-2xl font-semibold">{titleKey}</h1>
      <p className="text-sm text-slate-600">
        この画面は今後のタスクで実装予定です。
      </p>
    </section>
  );
}

export default function App() {
  const route = useRouterStore((s) => s.route);
  const navigate = useRouterStore((s) => s.navigate);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated());

  // Whenever auth flips, push the user to the right entry point.
  useEffect(() => {
    if (route.name === 'callback') return;
    if (!isAuthenticated && route.name !== 'signin') {
      navigate({ name: 'signin' });
    }
    if (isAuthenticated && route.name === 'signin') {
      navigate({ name: 'dashboard' });
    }
  }, [isAuthenticated, route, navigate]);

  if (route.name === 'callback') {
    return (
      <CallbackPage
        onAuthenticated={() => {
          navigate({ name: 'dashboard' });
        }}
      />
    );
  }

  if (!isAuthenticated) {
    return <SignInPage />;
  }

  return (
    <AppShell>
      {route.name === 'dashboard' && <DashboardPage />}
      {route.name === 'profiles' && <ProfileListPage />}
      {route.name === 'profile-create' && <ProfileCreatePage />}
      {route.name === 'profile-upload' && <ProfileUploadPage />}
      {route.name === 'profile-detail' && (
        <PlaceholderPage titleKey="Profile detail" />
      )}
      {route.name === 'synthesize' && <SynthesizePage />}
      {route.name === 'clone' && <ClonePage />}
      {route.name === 'jobs' && <JobListPage />}
      {route.name === 'job-detail' && <JobDetailPage jobId={route.jobId} />}
      {route.name === 'settings' && <SettingsPage />}
    </AppShell>
  );
}
