import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '@/i18n';
import { ProfileListPage } from '@/pages/ProfileListPage';
import { useAuthStore } from '@/stores/auth';
import { useRouterStore } from '@/stores/router';

vi.mock('@/lib/api/profiles', () => ({
  listProfiles: vi.fn(),
  getProfile: vi.fn(),
  getProfileDownloadUrl: vi.fn(),
  deleteProfile: vi.fn(),
}));

import {
  deleteProfile,
  getProfileDownloadUrl,
  listProfiles,
  type VoiceProfile,
} from '@/lib/api/profiles';

function renderWith(node: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(async () => {
  await i18n.changeLanguage('ja');
  useAuthStore.getState().setSession({ accessToken: 'tok', expiresIn: 3600 });
});

afterEach(() => {
  useAuthStore.getState().clear();
  vi.resetAllMocks();
});

const sampleProfiles: VoiceProfile[] = [
  {
    id: 'vp_1',
    name: 'Alice voice',
    source: 'uploaded',
    x_vector_only: false,
    ref_text: '',
    size_bytes: 1024,
    sha256: 'a',
    created_at: '2026-05-01T10:00:00Z',
  },
  {
    id: 'vp_2',
    name: 'Bob voice',
    source: 'generated',
    x_vector_only: true,
    ref_text: '',
    size_bytes: 2048,
    sha256: 'b',
    created_at: '2026-05-02T10:00:00Z',
  },
];

describe('ProfileListPage', () => {
  it('renders rows from the listing API', async () => {
    vi.mocked(listProfiles).mockResolvedValue(sampleProfiles);
    renderWith(<ProfileListPage />);
    await waitFor(() => {
      expect(screen.getByText('Alice voice')).toBeInTheDocument();
      expect(screen.getByText('Bob voice')).toBeInTheDocument();
    });
  });

  it('filters rows when a search query is typed', async () => {
    vi.mocked(listProfiles).mockResolvedValue(sampleProfiles);
    renderWith(<ProfileListPage />);
    await waitFor(() => screen.getByText('Alice voice'));
    await userEvent.type(
      screen.getByRole('searchbox'),
      'Bob',
    );
    expect(screen.queryByText('Alice voice')).not.toBeInTheDocument();
    expect(screen.getByText('Bob voice')).toBeInTheDocument();
  });

  it('shows empty-state copy when API returns no profiles', async () => {
    vi.mocked(listProfiles).mockResolvedValue([]);
    renderWith(<ProfileListPage />);
    await waitFor(() =>
      expect(
        screen.getByText(/プロファイルがまだありません/),
      ).toBeInTheDocument(),
    );
  });

  it('opens download SAS URL in a new window when Download is clicked', async () => {
    vi.mocked(listProfiles).mockResolvedValue(sampleProfiles);
    vi.mocked(getProfileDownloadUrl).mockResolvedValue({
      sas_url: 'https://stub.local/profiles/vp_1?sig=stub',
      expires_in_minutes: 60,
    });
    const openSpy = vi.spyOn(window, 'open').mockImplementation(() => null);
    renderWith(<ProfileListPage />);
    await waitFor(() => screen.getByText('Alice voice'));
    const [firstDownload] = screen.getAllByRole('button', {
      name: /ダウンロード/,
    });
    if (!firstDownload) throw new Error('expected at least one download button');
    await userEvent.click(firstDownload);
    await waitFor(() =>
      expect(openSpy).toHaveBeenCalledWith(
        'https://stub.local/profiles/vp_1?sig=stub',
        '_blank',
        'noopener',
      ),
    );
  });

  it('confirms before deleting a profile', async () => {
    vi.mocked(listProfiles).mockResolvedValue(sampleProfiles);
    vi.mocked(deleteProfile).mockResolvedValue(undefined);
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true);
    renderWith(<ProfileListPage />);
    await waitFor(() => screen.getByText('Alice voice'));
    const [firstDelete] = screen.getAllByRole('button', { name: /削除/ });
    if (!firstDelete) throw new Error('expected at least one delete button');
    await userEvent.click(firstDelete);
    expect(confirmSpy).toHaveBeenCalledOnce();
    await waitFor(() => expect(deleteProfile).toHaveBeenCalledWith('vp_1'));
  });

  it('navigates to profile-create when New action is clicked', async () => {
    vi.mocked(listProfiles).mockResolvedValue([]);
    renderWith(<ProfileListPage />);
    await userEvent.click(
      screen.getByRole('button', { name: /音声から作成/ }),
    );
    expect(useRouterStore.getState().route).toEqual({
      name: 'profile-create',
    });
  });
});
