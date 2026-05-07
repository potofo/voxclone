import { zodResolver } from '@hookform/resolvers/zod';
import { useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';

import { AudioDropzone } from '@/components/ui/AudioDropzone';
import { Button } from '@/components/ui/Button';
import { CharCounter } from '@/components/ui/CharCounter';
import { TermsModal } from '@/components/ui/TermsModal';
import { useCreateProfileFromAudio } from '@/hooks/useProfiles';
import { ApiError } from '@/lib/api/client';
import { useRouterStore } from '@/stores/router';

const REF_TEXT_MAX = 500;

const schema = z
  .object({
    refAudio: z
      .instanceof(File, { message: 'audio required' }),
    refText: z.string().max(REF_TEXT_MAX),
    xVectorOnly: z.boolean(),
    name: z.string(),
  })
  .refine((v) => v.xVectorOnly || v.refText.trim().length > 0, {
    path: ['refText'],
    message: 'ref_text is required when x_vector_only is false',
  });

export type ProfileCreateFormValues = z.infer<typeof schema>;

export function ProfileCreatePage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const [termsOpen, setTermsOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mutation = useCreateProfileFromAudio({
    onSuccess: () => navigate({ name: 'profiles' }),
  });

  const form = useForm<ProfileCreateFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      refAudio: undefined as unknown as File,
      refText: '',
      xVectorOnly: false,
      name: '',
    },
  });
  const refText = form.watch('refText');

  return (
    <section aria-labelledby="profile-create-heading" className="space-y-4 max-w-xl">
      <h1 id="profile-create-heading" className="text-2xl font-semibold">
        {t('profileCreate.title')}
      </h1>
      <form
        className="space-y-4"
        onSubmit={form.handleSubmit(() => {
          // Open terms modal first (Requirement 8.6).
          setTermsOpen(true);
        })}
      >
        <div>
          <label className="block text-sm font-medium">
            {t('profileCreate.refAudio')}
          </label>
          <p className="mt-1 text-xs text-slate-500">
            {t('profileCreate.refAudioHelp')}
          </p>
          <Controller
            name="refAudio"
            control={form.control}
            render={({ field }) => (
              <div className="mt-2">
                <AudioDropzone
                  value={(field.value as File | null) ?? null}
                  onChange={(file) =>
                    field.onChange(file ?? (undefined as unknown as File))
                  }
                  onError={setError}
                />
              </div>
            )}
          />
          {form.formState.errors.refAudio ? (
            <p role="alert" className="mt-1 text-xs text-red-600">
              {form.formState.errors.refAudio.message as string}
            </p>
          ) : null}
        </div>

        <div>
          <label
            htmlFor="ref-text"
            className="flex items-center justify-between text-sm font-medium"
          >
            <span>{t('profileCreate.refText')}</span>
            <CharCounter current={refText.length} max={REF_TEXT_MAX} />
          </label>
          <p className="mt-1 text-xs text-slate-500">
            {t('profileCreate.refTextHelp')}
          </p>
          <textarea
            id="ref-text"
            rows={4}
            maxLength={REF_TEXT_MAX + 50}
            {...form.register('refText')}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          />
          {form.formState.errors.refText ? (
            <p role="alert" className="mt-1 text-xs text-red-600">
              {form.formState.errors.refText.message as string}
            </p>
          ) : null}
        </div>

        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            {...form.register('xVectorOnly')}
            className="h-4 w-4"
          />
          <span>{t('profileCreate.xVectorOnly')}</span>
        </label>

        <div>
          <label htmlFor="profile-name" className="block text-sm font-medium">
            {t('profileCreate.name')}
          </label>
          <input
            id="profile-name"
            type="text"
            maxLength={128}
            {...form.register('name')}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          />
        </div>

        {error ? (
          <p role="alert" className="text-sm text-red-600">
            {error}
          </p>
        ) : null}
        {mutation.isError ? (
          <p role="alert" className="text-sm text-red-600">
            {mutation.error instanceof ApiError
              ? mutation.error.problem.detail ?? mutation.error.message
              : (mutation.error as Error).message}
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
          <Button type="submit" loading={mutation.isPending}>
            {t('profileCreate.submit')}
          </Button>
        </div>
      </form>

      <TermsModal
        open={termsOpen}
        onAgree={() => {
          setTermsOpen(false);
          const values = form.getValues();
          mutation.mutate({
            ref_audio: values.refAudio,
            ref_text: values.refText,
            x_vector_only: values.xVectorOnly,
            name: values.name || undefined,
          });
        }}
        onDecline={() => setTermsOpen(false)}
      />
    </section>
  );
}
