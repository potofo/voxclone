import { useTranslation } from 'react-i18next';

import { useJobs } from '@/hooks/useJobs';
import type { JobStatus } from '@/lib/api/jobs';
import { useRouterStore } from '@/stores/router';

const STATUS_TONE: Record<JobStatus, string> = {
  pending: 'bg-slate-100 text-slate-700',
  running: 'bg-blue-100 text-blue-700',
  succeeded: 'bg-emerald-100 text-emerald-700',
  failed: 'bg-red-100 text-red-700',
  cancelled: 'bg-amber-100 text-amber-700',
};

export function JobListPage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const { data, isLoading, isError } = useJobs();

  return (
    <section aria-labelledby="job-list-heading" className="space-y-4">
      <h1 id="job-list-heading" className="text-2xl font-semibold">
        {t('jobs.title')}
      </h1>
      {isLoading ? (
        <p role="status" className="text-sm text-slate-600">
          {t('common.loading')}
        </p>
      ) : isError ? (
        <p role="alert" className="text-sm text-red-600">
          {t('errors.fetchFailed')}
        </p>
      ) : (data?.length ?? 0) === 0 ? (
        <p className="text-sm text-slate-600">{t('jobs.noJobs')}</p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-slate-600">
              <th scope="col" className="px-2 py-2">
                {t('jobs.columnId')}
              </th>
              <th scope="col" className="px-2 py-2">
                {t('jobs.columnType')}
              </th>
              <th scope="col" className="px-2 py-2">
                {t('jobs.columnStatus')}
              </th>
              <th scope="col" className="px-2 py-2">
                {t('jobs.columnCreatedAt')}
              </th>
            </tr>
          </thead>
          <tbody>
            {(data ?? []).map((job) => (
              <tr
                key={job.id}
                className="border-b border-slate-100 hover:bg-slate-50"
              >
                <td className="px-2 py-2 align-top">
                  <button
                    type="button"
                    onClick={() =>
                      navigate({ name: 'job-detail', jobId: job.id })
                    }
                    className="font-mono text-xs text-brand-dark hover:underline"
                  >
                    {job.id}
                  </button>
                </td>
                <td className="px-2 py-2 align-top">{job.type}</td>
                <td className="px-2 py-2 align-top">
                  <span
                    data-testid={`status-${job.id}`}
                    className={`rounded px-2 py-0.5 text-xs uppercase ${STATUS_TONE[job.status]}`}
                  >
                    {job.status}
                  </span>
                </td>
                <td className="px-2 py-2 align-top">
                  {new Date(job.created_at).toLocaleString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
