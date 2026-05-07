import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AudioPlayer } from '@/components/ui/AudioPlayer';
import { Button } from '@/components/ui/Button';
import { CharCounter } from '@/components/ui/CharCounter';
import { useProfiles } from '@/hooks/useProfiles';
import { useSynthesize } from '@/hooks/useSynthesize';
import { ApiError } from '@/lib/api/client';
import { isSyncSynthesizeResponse, type SynthesizeResponse } from '@/lib/api/jobs';
import { useRouterStore } from '@/stores/router';

const TEXT_MAX = 2_000;
const SYNC_MAX = 200;

const LANGUAGES: ReadonlyArray<{
  value: 'Auto' | 'Japanese' | 'English' | 'Chinese' | 'Korean';
  label: string;
}> = [
  { value: 'Auto', label: 'Auto' },
  { value: 'Japanese', label: 'Japanese' },
  { value: 'English', label: 'English' },
  { value: 'Chinese', label: 'Chinese' },
  { value: 'Korean', label: 'Korean' },
];

export function SynthesizePage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const profiles = useProfiles();
  const initialProfileId = (() => {
    const r = useRouterStore.getState().route;
    return r.name === 'synthesize' ? r.profileId ?? '' : '';
  })();

  const [profileId, setProfileId] = useState(initialProfileId);
  const [text, setText] = useState('');
  const [language, setLanguage] = useState<typeof LANGUAGES[number]['value']>(
    'Auto',
  );
  const [syncMode, setSyncMode] = useState(false);
  const [result, setResult] = useState<SynthesizeResponse | null>(null);

  const synth = useSynthesize({ onSuccess: setResult });

  const canSubmit = profileId !== '' && text.length > 0 && text.length <= TEXT_MAX;
  const syncDisabled = text.length > SYNC_MAX;

  return (
    <section aria-labelledby="synth-heading" className="space-y-4 max-w-2xl">
      <h1 id="synth-heading" className="text-2xl font-semibold">
        {t('synthesize.title')}
      </h1>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!canSubmit) return;
          synth.mutate({
            profile_id: profileId,
            text,
            language,
            async_mode: !syncMode,
          });
        }}
      >
        <div>
          <label htmlFor="synth-profile" className="block text-sm font-medium">
            {t('synthesize.selectProfile')}
          </label>
          <select
            id="synth-profile"
            value={profileId}
            onChange={(e) => setProfileId(e.target.value)}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">{t('synthesize.noProfile')}</option>
            {(profiles.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name || p.id}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor="synth-text"
            className="flex items-center justify-between text-sm font-medium"
          >
            <span>{t('synthesize.text')}</span>
            <CharCounter current={text.length} max={TEXT_MAX} />
          </label>
          <p className="mt-1 text-xs text-slate-500">
            {t('synthesize.textHelp')}
          </p>
          <textarea
            id="synth-text"
            rows={6}
            maxLength={TEXT_MAX + 100}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          />
        </div>

        <div>
          <label htmlFor="synth-lang" className="block text-sm font-medium">
            {t('synthesize.language')}
          </label>
          <select
            id="synth-lang"
            value={language}
            onChange={(e) =>
              setLanguage(e.target.value as typeof LANGUAGES[number]['value'])
            }
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm"
          >
            {LANGUAGES.map((l) => (
              <option key={l.value} value={l.value}>
                {l.label}
              </option>
            ))}
          </select>
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={syncMode && !syncDisabled}
            disabled={syncDisabled}
            onChange={(e) => setSyncMode(e.target.checked)}
            className="h-4 w-4"
          />
          <span>{t('synthesize.syncMode')}</span>
        </label>

        {synth.isError ? (
          <p role="alert" className="text-sm text-red-600">
            {synth.error instanceof ApiError
              ? synth.error.problem.detail ?? synth.error.message
              : (synth.error as Error).message}
          </p>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={() => navigate({ name: 'profiles' })}
          >
            {t('common.cancel')}
          </Button>
          <Button
            type="submit"
            loading={synth.isPending}
            disabled={!canSubmit}
          >
            {t('synthesize.submit')}
          </Button>
        </div>
      </form>

      {result ? (
        <div role="status" className="space-y-3" data-testid="synth-result">
          {isSyncSynthesizeResponse(result) ? (
            <AudioPlayer src={result.sas_url} />
          ) : (
            <div className="rounded border border-slate-200 bg-white p-4 text-sm">
              <p>{t('synthesize.queued', { jobId: result.job_id })}</p>
              <p className="mt-2">
                <button
                  type="button"
                  onClick={() =>
                    navigate({ name: 'job-detail', jobId: result.job_id })
                  }
                  className="text-brand-dark hover:underline"
                >
                  {result.status_url}
                </button>
              </p>
            </div>
          )}
        </div>
      ) : null}
    </section>
  );
}
