import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AudioDropzone } from '@/components/ui/AudioDropzone';
import { AudioPlayer } from '@/components/ui/AudioPlayer';
import { Button } from '@/components/ui/Button';
import { CharCounter } from '@/components/ui/CharCounter';
import { TermsModal } from '@/components/ui/TermsModal';
import { useCloneVoice } from '@/hooks/useSynthesize';
import { ApiError } from '@/lib/api/client';
import { isSyncSynthesizeResponse, type SynthesizeResponse } from '@/lib/api/jobs';
import { useRouterStore } from '@/stores/router';

const REF_TEXT_MAX = 500;
const TEXT_MAX = 2_000;

export function ClonePage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const [refAudio, setRefAudio] = useState<File | null>(null);
  const [audioError, setAudioError] = useState<string | null>(null);
  const [refText, setRefText] = useState('');
  const [text, setText] = useState('');
  const [xVectorOnly, setXVectorOnly] = useState(false);
  const [termsOpen, setTermsOpen] = useState(false);
  const [result, setResult] = useState<SynthesizeResponse | null>(null);
  const cloneVoice = useCloneVoice({ onSuccess: setResult });

  const refTextOk = xVectorOnly || refText.trim().length > 0;
  const canSubmit =
    refAudio !== null &&
    text.length > 0 &&
    text.length <= TEXT_MAX &&
    refTextOk;

  return (
    <section aria-labelledby="clone-heading" className="space-y-4 max-w-2xl">
      <h1 id="clone-heading" className="text-2xl font-semibold">
        {t('clone.title')}
      </h1>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!canSubmit) return;
          setTermsOpen(true);
        }}
      >
        <div>
          <label className="block text-sm font-medium">
            {t('clone.refAudio')}
          </label>
          <div className="mt-2">
            <AudioDropzone
              value={refAudio}
              onChange={(file) => {
                setRefAudio(file);
                setAudioError(null);
              }}
              onError={setAudioError}
            />
          </div>
          {audioError ? (
            <p role="alert" className="mt-1 text-xs text-red-600">
              {audioError}
            </p>
          ) : null}
        </div>

        <div>
          <label
            htmlFor="clone-ref-text"
            className="flex items-center justify-between text-sm font-medium"
          >
            <span>{t('clone.refText')}</span>
            <CharCounter current={refText.length} max={REF_TEXT_MAX} />
          </label>
          <textarea
            id="clone-ref-text"
            rows={3}
            maxLength={REF_TEXT_MAX + 50}
            value={refText}
            onChange={(e) => setRefText(e.target.value)}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={xVectorOnly}
            onChange={(e) => setXVectorOnly(e.target.checked)}
            className="h-4 w-4"
          />
          <span>{t('profileCreate.xVectorOnly')}</span>
        </label>

        <div>
          <label
            htmlFor="clone-text"
            className="flex items-center justify-between text-sm font-medium"
          >
            <span>{t('clone.text')}</span>
            <CharCounter current={text.length} max={TEXT_MAX} />
          </label>
          <textarea
            id="clone-text"
            rows={5}
            maxLength={TEXT_MAX + 100}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        {cloneVoice.isError ? (
          <p role="alert" className="text-sm text-red-600">
            {cloneVoice.error instanceof ApiError
              ? cloneVoice.error.problem.detail ?? cloneVoice.error.message
              : (cloneVoice.error as Error).message}
          </p>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button
            type="button"
            variant="secondary"
            onClick={() => navigate({ name: 'dashboard' })}
          >
            {t('common.cancel')}
          </Button>
          <Button type="submit" disabled={!canSubmit} loading={cloneVoice.isPending}>
            {t('clone.submit')}
          </Button>
        </div>
      </form>

      {result ? (
        <div role="status" className="space-y-3" data-testid="clone-result">
          {isSyncSynthesizeResponse(result) ? (
            <AudioPlayer src={result.sas_url} />
          ) : (
            <p className="text-sm">
              {t('synthesize.queued', { jobId: result.job_id })}
            </p>
          )}
        </div>
      ) : null}

      <TermsModal
        open={termsOpen}
        onAgree={() => {
          setTermsOpen(false);
          if (refAudio === null) return;
          cloneVoice.mutate({
            ref_audio: refAudio,
            ref_text: refText,
            text,
            x_vector_only: xVectorOnly,
            async_mode: true,
          });
        }}
        onDecline={() => setTermsOpen(false)}
      />
    </section>
  );
}
