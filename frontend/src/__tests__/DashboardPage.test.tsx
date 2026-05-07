import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '@/i18n';
import { DashboardPage } from '@/pages/DashboardPage';
import { useAuthStore } from '@/stores/auth';

vi.mock('@/lib/api/profiles', () => ({
  listProfiles: vi.fn(),
}));

vi.mock('@/lib/api/jobs', () => ({
  listJobs: vi.fn(),
}));

import { listJobs } from '@/lib/api/jobs';
import { listProfiles } from '@/lib/api/profiles';

function renderWith(node: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(async () => {
  await i18n.changeLanguage('ja');
  useAuthStore
    .getState()
    .setSession({ accessToken: 'tok', expiresIn: 3600 });
});

afterEach(() => {
  useAuthStore.getState().clear();
  vi.resetAllMocks();
});

describe('DashboardPage', () => {
  it('shows profile count and active job count from API', async () => {
    vi.mocked(listProfiles).mockResolvedValue([
      {
        id: 'vp_1',
        name: 'Alice',
        source: 'uploaded',
        x_vector_only: false,
        ref_text: '',
        size_bytes: 1024,
        sha256: 'a',
        created_at: new Date().toISOString(),
      },
      {
        id: 'vp_2',
        name: 'Bob',
        source: 'generated',
        x_vector_only: true,
        ref_text: '',
        size_bytes: 2048,
        sha256: 'b',
        created_at: new Date().toISOString(),
      },
    ]);
    vi.mocked(listJobs).mockResolvedValue([
      {
        id: 'job_1',
        type: 'synthesize',
        status: 'running',
        created_at: new Date().toISOString(),
      },
      {
        id: 'job_2',
        type: 'synthesize',
        status: 'succeeded',
        created_at: new Date().toISOString(),
      },
    ]);
    renderWith(<DashboardPage />);
    await waitFor(() =>
      expect(screen.getByTestId('stat-profiles')).toHaveTextContent('2'),
    );
    expect(screen.getByTestId('stat-active-jobs')).toHaveTextContent('1');
    // Recent jobs include the running job.
    expect(screen.getByTestId('job-status-job_1')).toHaveTextContent(
      'running',
    );
  });

  it('renders no-jobs message when API returns empty list', async () => {
    vi.mocked(listProfiles).mockResolvedValue([]);
    vi.mocked(listJobs).mockResolvedValue([]);
    renderWith(<DashboardPage />);
    await waitFor(() =>
      expect(screen.getByTestId('stat-profiles')).toHaveTextContent('0'),
    );
    expect(screen.getByText(/まだありません/)).toBeInTheDocument();
  });
});
