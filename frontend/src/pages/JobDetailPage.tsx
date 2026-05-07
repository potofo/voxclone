import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';

import { AudioPlayer } from '@/components/ui/AudioPlayer';
import { Button } from '@/components/ui/Button';
import { useCancelJob, useJob } from '@/hooks/useJobs';
import { useJobStream } from '@/hooks/useJobStream';
import { useRouterStore } from '@/stores/router';

export interface JobDetailPageProps {
  jobId: string;
}

function ProgressBar({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  return (
    <div
      role="progressbar"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-2 w-full overflow-hidden rounded bg-slate-200"
    >
      <div
        className="h-full bg-brand"
        style={{ width: `${pct}%` }}
        data-testid="progress-fill"
      />
    </div>
  );
}

export function JobDetailPage({ jobId }: JobDetailPageProps) {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const { data: job, isLoading, refetch } = useJob(jobId);
  const cancelMutation = useCancelJob();

  // Subscribe to SSE only while the job is non-terminal.
  const enabled = !job?.status
    ? true
    : job.status === 'pending' || job.status === 'running';
  const stream = useJobStream(enabled ? jobId : null);

  // When the SSE stream reaches a terminal event, refresh the REST view so
  // result/error fields are populated for rendering.
  useEffect(() => {
    if (stream.done) void refetch();
  }, [stream.done, refetch]);

  const progress = (() => {
    const fromJob = job?.progress;
    if (typeof fromJob === 'number') return fromJob;
    return null;
  })();

  const isColdStart =
    job?.status === 'pending' &&
    job.started_at == null &&
    Date.now() - new Date(job.created_at ?? Date.now()).getTime() < 60_000;

  const outputUrl =
    job?.result_json && typeof job.result_json === 'object'
      ? ((job.result_json as { sas_url?: string }).sas_url ?? null)
      : null;

  return (
    <section aria-labelledby="job-detail-heading" className="space-y-4 max-w-2xl">
      <header className="flex items-center justify-between">
        <h1 id="job-detail-heading" className="text-2xl font-semibold">
          {t('jobs.detailTitle')}
        </h1>
        <Button
          variant="secondary"
          onClick={() => navigate({ name: 'jobs' })}
        >
          {t('common.back')}
        </Button>
      </header>

      {isLoading || !job ? (
        <p role="status" className="text-sm text-slate-600">
          {t('common.loading')}
        </p>
      ) : (
        <div className="space-y-4 rounded border border-slate-200 bg-white p-4">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
            <dt className="text-slate-500">ID</dt>
            <dd className="font-mono text-xs">{job.id}</dd>
            <dt className="text-slate-500">{t('jobs.columnType')}</dt>
            <dd>{job.type}</dd>
            <dt className="text-slate-500">{t('jobs.columnStatus')}</dt>
            <dd data-testid="job-status">{job.status}</dd>
            <dt className="text-slate-500">{t('jobs.columnCreatedAt')}</dt>
            <dd>{new Date(job.created_at).toLocaleString()}</dd>
          </dl>

          {progress !== null ? (
            <div>
              <p className="mb-1 text-xs text-slate-500">
                {t('jobs.progressLabel')}
              </p>
              <ProgressBar value={progress} />
            </div>
          ) : null}

          {isColdStart ? (
            <p
              role="status"
              data-testid="cold-start"
              className="rounded bg-amber-50 px-3 py-2 text-xs text-amber-700"
            >
              {t('jobs.coldStart')}
            </p>
          ) : null}

          {outputUrl ? <AudioPlayer src={outputUrl} /> : null}

          {job.error_json ? (
            <p role="alert" className="text-sm text-red-600">
              {job.error_json.code} {job.error_json.detail}
            </p>
          ) : null}

          {(job.status === 'pending' || job.status === 'running') && (
            <div className="flex justify-end">
              <Button
                variant="danger"
                onClick={() => {
                  if (window.confirm(t('jobs.cancelConfirm') ?? '')) {
                    cancelMutation.mutate(job.id);
                  }
                }}
                loading={cancelMutation.isPending}
              >
                {t('jobs.cancel')}
              </Button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
