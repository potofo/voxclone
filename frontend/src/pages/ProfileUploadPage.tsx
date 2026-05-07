import { zodResolver } from '@hookform/resolvers/zod';
import { Controller, useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';

import { Button } from '@/components/ui/Button';
import { useUploadProfile } from '@/hooks/useProfiles';
import { ApiError } from '@/lib/api/client';
import { useRouterStore } from '@/stores/router';

const PT_MAX_BYTES = 50 * 1024 * 1024;

const schema = z.object({
  ptFile: z
    .instanceof(File, { message: 'pt file required' })
    .refine((f) => f.name.toLowerCase().endsWith('.pt'), {
      message: 'must be a .pt file',
    })
    .refine((f) => f.size <= PT_MAX_BYTES, {
      message: 'file exceeds 50 MB',
    }),
  name: z.string(),
});

type FormValues = z.infer<typeof schema>;

export function ProfileUploadPage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const mutation = useUploadProfile({
    onSuccess: () => navigate({ name: 'profiles' }),
  });

  const form = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { ptFile: undefined as unknown as File, name: '' },
  });

  return (
    <section
      aria-labelledby="profile-upload-heading"
      className="space-y-4 max-w-xl"
    >
      <h1 id="profile-upload-heading" className="text-2xl font-semibold">
        {t('profileUpload.title')}
      </h1>
      <form
        className="space-y-4"
        onSubmit={form.handleSubmit((values) => {
          mutation.mutate({
            pt_file: values.ptFile,
            name: values.name || undefined,
          });
        })}
      >
        <div>
          <label htmlFor="pt-file" className="block text-sm font-medium">
            {t('profileUpload.ptFile')}
          </label>
          <p className="mt-1 text-xs text-slate-500">
            {t('profileUpload.ptHelp')}
          </p>
          <Controller
            name="ptFile"
            control={form.control}
            render={({ field }) => (
              <input
                id="pt-file"
                type="file"
                accept=".pt"
                onChange={(e) =>
                  field.onChange(
                    e.target.files?.[0] ?? (undefined as unknown as File),
                  )
                }
                className="mt-2 block w-full text-sm"
              />
            )}
          />
          {form.formState.errors.ptFile ? (
            <p role="alert" className="mt-1 text-xs text-red-600">
              {form.formState.errors.ptFile.message as string}
            </p>
          ) : null}
        </div>

        <div>
          <label htmlFor="upload-name" className="block text-sm font-medium">
            {t('profileUpload.name')}
          </label>
          <input
            id="upload-name"
            type="text"
            maxLength={128}
            {...form.register('name')}
            className="mt-2 block w-full rounded border border-slate-300 px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand"
          />
        </div>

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
            {t('profileUpload.submit')}
          </Button>
        </div>
      </form>
    </section>
  );
}
