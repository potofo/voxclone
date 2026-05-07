import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from '@/components/ui/Button';
import {
  fetchProfileDownloadUrl,
  useDeleteProfile,
  useProfiles,
} from '@/hooks/useProfiles';
import { ApiError } from '@/lib/api/client';
import type { VoiceProfile } from '@/lib/api/profiles';
import { useRouterStore } from '@/stores/router';

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  const i = Math.min(units.length - 1, Math.floor(Math.log10(bytes) / 3));
  return `${(bytes / 10 ** (i * 3)).toFixed(1)} ${units[i]}`;
}

export function ProfileListPage() {
  const { t } = useTranslation();
  const navigate = useRouterStore((s) => s.navigate);
  const { data, isLoading, isError } = useProfiles();
  const deleteProfile = useDeleteProfile();
  const [filter, setFilter] = useState('');

  const filtered: VoiceProfile[] = useMemo(() => {
    const all = data ?? [];
    if (!filter.trim()) return all;
    const q = filter.toLowerCase();
    return all.filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        p.id.toLowerCase().includes(q),
    );
  }, [data, filter]);

  return (
    <section aria-labelledby="profile-list-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1
          id="profile-list-heading"
          className="text-2xl font-semibold"
        >
          {t('profiles.title')}
        </h1>
        <div className="flex gap-2">
          <Button
            type="button"
            onClick={() => navigate({ name: 'profile-create' })}
          >
            {t('profiles.newFromAudio')}
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => navigate({ name: 'profile-upload' })}
          >
            {t('profiles.uploadPt')}
          </Button>
        </div>
      </div>

      <div>
        <label className="block text-sm">
          <span className="sr-only">{t('profiles.search')}</span>
          <input
            type="search"
            placeholder={t('profiles.search') ?? 'Search'}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="w-full rounded border border-slate-300 px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand sm-mobile:w-72"
          />
        </label>
      </div>

      {isLoading ? (
        <p role="status" className="text-sm text-slate-600">
          {t('common.loading')}
        </p>
      ) : isError ? (
        <p role="alert" className="text-sm text-red-600">
          {t('errors.fetchFailed')}
        </p>
      ) : filtered.length === 0 ? (
        <p className="text-sm text-slate-600">{t('profiles.noProfiles')}</p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-slate-600">
              <th scope="col" className="px-2 py-2">
                {t('profiles.columnName')}
              </th>
              <th scope="col" className="px-2 py-2">
                {t('profiles.columnSource')}
              </th>
              <th scope="col" className="px-2 py-2">
                {t('profiles.columnCreatedAt')}
              </th>
              <th scope="col" className="px-2 py-2 text-right">
                {t('profiles.columnActions')}
              </th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((profile) => (
              <tr key={profile.id} className="border-b border-slate-100">
                <td className="px-2 py-2 align-top">
                  <button
                    type="button"
                    className="font-medium text-brand-dark hover:underline"
                    onClick={() =>
                      navigate({
                        name: 'profile-detail',
                        profileId: profile.id,
                      })
                    }
                  >
                    {profile.name || profile.id}
                  </button>
                  <div className="text-xs text-slate-500">
                    {profile.id} · {formatBytes(profile.size_bytes)}
                  </div>
                </td>
                <td className="px-2 py-2 align-top">
                  {profile.source === 'generated'
                    ? t('profiles.sourceGenerated')
                    : t('profiles.sourceUploaded')}
                </td>
                <td className="px-2 py-2 align-top">
                  {new Date(profile.created_at).toLocaleString()}
                </td>
                <td className="px-2 py-2 align-top text-right">
                  <div className="flex flex-wrap justify-end gap-2">
                    <Button
                      variant="secondary"
                      onClick={async () => {
                        try {
                          const { sas_url } = await fetchProfileDownloadUrl(
                            profile.id,
                          );
                          window.open(sas_url, '_blank', 'noopener');
                        } catch (err) {
                          if (err instanceof ApiError) {
                            window.alert(err.problem.detail ?? err.message);
                          } else {
                            window.alert(t('errors.fetchFailed') ?? 'error');
                          }
                        }
                      }}
                    >
                      {t('common.download')}
                    </Button>
                    <Button
                      variant="danger"
                      onClick={() => {
                        if (window.confirm(t('profiles.deleteConfirm') ?? '')) {
                          deleteProfile.mutate(profile.id);
                        }
                      }}
                    >
                      {t('common.delete')}
                    </Button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
