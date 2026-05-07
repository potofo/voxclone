import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/Button';
import { useJobs } from '@/hooks/useJobs';
import { useProfiles } from '@/hooks/useProfiles';
import type { JobListItem } from '@/lib/api/jobs';
import { useRouterStore } from '@/stores/router';

function StatCard({
  label,
  value,
  testId,
}: {
  label: string;
  value: string | number;
  testId: string;
}) {
  return (
    <div
      data-testid={testId}
      className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
    >
      <p className="text-sm text-slate-500">{label}</p>
      <p className="mt-2 text-3xl font-semibold">{value}</p>
    </div>
  );
}

export function DashboardPage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const profiles = useProfiles();
  const jobs = useJobs();

  const profileCount = profiles.data?.length ?? 0;
  const activeJobs =
    jobs.data?.filter(
      (j: JobListItem) => j.status === 'pending' || j.status === 'running',
    ).length ?? 0;
  const recentJobs = jobs.data?.slice(0, 5) ?? [];

  return (
    <section aria-labelledby="dashboard-heading" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 id="dashboard-heading" className="text-2xl font-semibold">
          {t('dashboard.title')}
        </h1>
        <div className="flex gap-2">
          <Button onClick={() => navigate({ name: 'profile-create' })}>
            {t('dashboard.createProfile')}
          </Button>
          <Button
            variant="secondary"
            onClick={() => navigate({ name: 'synthesize' })}
          >
            {t('dashboard.synthesizeNow')}
          </Button>
        </div>
      </div>

      <div className="grid gap-4 sm-mobile:grid-cols-1 tablet:grid-cols-2 desktop:grid-cols-2">
        <StatCard
          testId="stat-profiles"
          label={t('dashboard.totalProfiles')}
          value={profileCount}
        />
        <StatCard
          testId="stat-active-jobs"
          label={t('dashboard.activeJobs')}
          value={activeJobs}
        />
      </div>

      <div className="space-y-2">
        <h2 className="text-lg font-semibold">{t('dashboard.recentJobs')}</h2>
        {recentJobs.length === 0 ? (
          <p className="text-sm text-slate-600">{t('dashboard.noJobs')}</p>
        ) : (
          <ul className="divide-y divide-slate-100 rounded border border-slate-200 bg-white">
            {recentJobs.map((job) => (
              <li
                key={job.id}
                className="flex items-center justify-between px-3 py-2 text-sm"
              >
                <span>
                  <span className="font-medium">{job.type}</span>{' '}
                  <span className="text-slate-500">{job.id}</span>
                </span>
                <span
                  data-testid={`job-status-${job.id}`}
                  className="rounded bg-slate-100 px-2 py-0.5 text-xs uppercase"
                >
                  {job.status}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
