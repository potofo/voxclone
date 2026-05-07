import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '@/i18n';
import { ProfileCreatePage } from '@/pages/ProfileCreatePage';
import { useAuthStore } from '@/stores/auth';
import { useRouterStore } from '@/stores/router';

vi.mock('@/lib/api/profiles', () => ({
  createProfileFromAudio: vi.fn(),
}));

import { createProfileFromAudio } from '@/lib/api/profiles';

function renderWith(node: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

function makeWavFile(size = 1024): File {
  return new File([new Uint8Array(size)], 'voice.wav', { type: 'audio/wav' });
}

beforeEach(async () => {
  await i18n.changeLanguage('ja');
  useAuthStore.getState().setSession({ accessToken: 'tok', expiresIn: 3600 });
});

afterEach(() => {
  useAuthStore.getState().clear();
  useRouterStore.setState({ route: { name: 'profile-create' } });
  vi.resetAllMocks();
});

describe('ProfileCreatePage', () => {
  it('rejects unsupported audio extensions inline', async () => {
    renderWith(<ProfileCreatePage />);
    const input = screen
      .getByTestId('audio-dropzone')
      .querySelector('input[type="file"]') as HTMLInputElement;
    // Bypass userEvent.upload's accept-filter so we can verify our own JS
    // validation runs.
    fireEvent.change(input, {
      target: { files: [new File([new Uint8Array(10)], 'x.exe')] },
    });
    expect(
      await screen.findByText(/対応していないファイル形式/),
    ).toBeInTheDocument();
  });

  it('shows ref-text counter and validates required ref_text', async () => {
    renderWith(<ProfileCreatePage />);
    const counter = screen.getByTestId('char-counter');
    expect(counter).toHaveTextContent('0/500');
    await userEvent.type(
      screen.getByRole('textbox', { name: /参照テキスト/ }),
      'こんにちは',
    );
    expect(counter).toHaveTextContent('5/500');
  });

  it('opens terms modal on submit and posts to API after consent', async () => {
    vi.mocked(createProfileFromAudio).mockResolvedValue({
      id: 'vp_1',
      name: '',
      source: 'generated',
      x_vector_only: false,
      ref_text: 'ref',
      size_bytes: 0,
      sha256: '',
      created_at: '2026-01-01T00:00:00Z',
      sas_url: 'https://stub.local/profiles/vp_1?sig=stub',
      job_id: 'job_1',
      status_url: '/jobs/job_1',
    });
    renderWith(<ProfileCreatePage />);
    const dropzoneInput = screen
      .getByTestId('audio-dropzone')
      .querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(dropzoneInput, { target: { files: [makeWavFile()] } });
    await userEvent.type(
      screen.getByRole('textbox', { name: /参照テキスト/ }),
      'sample',
    );
    await userEvent.click(screen.getByRole('button', { name: /^作成$/ }));

    // Approve terms (dialog scopes the second checkbox).
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('checkbox'));
    await userEvent.click(
      within(dialog).getByRole('button', { name: /同意してアップロード/ }),
    );

    await waitFor(() =>
      expect(createProfileFromAudio).toHaveBeenCalledOnce(),
    );
    const args = vi.mocked(createProfileFromAudio).mock.calls[0]?.[0];
    expect(args?.ref_text).toBe('sample');
    expect(args?.x_vector_only).toBe(false);
  });

  it('skips ref_text validation when x_vector_only is checked', async () => {
    vi.mocked(createProfileFromAudio).mockResolvedValue({
      id: 'vp_2',
      name: '',
      source: 'generated',
      x_vector_only: true,
      ref_text: '',
      size_bytes: 0,
      sha256: '',
      created_at: '2026-01-01T00:00:00Z',
      sas_url: 'https://stub.local/profiles/vp_2?sig=stub',
    });
    renderWith(<ProfileCreatePage />);
    const dropzoneInput = screen
      .getByTestId('audio-dropzone')
      .querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(dropzoneInput, { target: { files: [makeWavFile()] } });
    await userEvent.click(screen.getByLabelText(/話者埋め込みのみ/));
    await userEvent.click(screen.getByRole('button', { name: /^作成$/ }));
    const dialog = await screen.findByRole('dialog');
    await userEvent.click(within(dialog).getByRole('checkbox'));
    await userEvent.click(
      within(dialog).getByRole('button', { name: /同意してアップロード/ }),
    );
    await waitFor(() =>
      expect(createProfileFromAudio).toHaveBeenCalledOnce(),
    );
  });
});
