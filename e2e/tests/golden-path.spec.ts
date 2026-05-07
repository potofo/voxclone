import { expect, test } from '@playwright/test';

/**
 * Golden path: sign-in → profile create → synthesize → download.
 *
 * Mocks the backend at the network layer so the test can run against the
 * dev server without a live deployment. Real-environment runs override
 * ``E2E_USE_MOCK=false`` and rely on a pre-seeded test tenant.
 */
test.describe('golden path', () => {
  test.beforeEach(async ({ page }) => {
    if (process.env.E2E_USE_MOCK === 'false') return;

    await page.route('**/api/auth/refresh', async (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'mock-jwt',
          expires_in: 3600,
          token_type: 'Bearer',
        }),
      }),
    );
    await page.route('**/api/voices/profiles', async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 'vp_e2e',
            name: 'E2E Voice',
            source: 'generated',
            x_vector_only: false,
            ref_text: 'こんにちは',
            size_bytes: 0,
            sha256: '',
            created_at: new Date().toISOString(),
            sas_url: 'https://stub.local/profiles/vp_e2e?sig=stub',
            job_id: 'job_create_1',
            status_url: '/jobs/job_create_1',
          }),
        });
      } else {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify([
            {
              id: 'vp_e2e',
              name: 'E2E Voice',
              source: 'generated',
              x_vector_only: false,
              ref_text: 'こんにちは',
              size_bytes: 1024,
              sha256: 'a',
              created_at: new Date().toISOString(),
            },
          ]),
        });
      }
    });
    await page.route('**/api/voices/synthesize', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          job_id: 'job_synth_1',
          status_url: '/jobs/job_synth_1',
          stream_url: '/jobs/job_synth_1/stream',
          status: 'succeeded',
          sas_url: 'https://stub.local/outputs/job_synth_1.wav?sig=stub',
          expires_in_minutes: 60,
        }),
      });
    });
    await page.route('**/api/jobs', async (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: '[]',
      }),
    );
  });

  test('user signs in, creates a profile, synthesises, and sees a player', async ({
    page,
  }) => {
    await page.goto('/auth/callback');
    await expect(
      page.getByRole('heading', { name: /Qwen3-TTS/ }),
    ).toBeVisible();

    // Navigate to profile create.
    await page.getByRole('button', { name: /プロファイル|Profiles/ }).click();
    await page.getByRole('button', { name: /音声から作成|Create from audio/ }).click();
    await expect(
      page.getByRole('heading', { name: /音声からプロファイル作成|Create profile/ }),
    ).toBeVisible();

    // Fill the form (file input + ref text).
    const audioInput = page.locator('input[type="file"]').first();
    await audioInput.setInputFiles({
      name: 'voice.wav',
      mimeType: 'audio/wav',
      buffer: Buffer.from(
        'RIFF\x24\x00\x00\x00WAVE' + '\x00'.repeat(1024),
        'binary',
      ),
    });
    await page
      .getByRole('textbox', { name: /参照テキスト|Reference text/ })
      .fill('こんにちは');
    await page.getByRole('button', { name: /^作成$|Create/ }).click();

    // Approve terms.
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.getByRole('checkbox').check();
    await page
      .getByRole('button', { name: /同意してアップロード|Agree and upload/ })
      .click();

    // Synthesize.
    await page.getByRole('button', { name: /合成$|Synthesize$/ }).first().click();
    await expect(
      page.getByRole('heading', { name: /合成|Synthesize/ }),
    ).toBeVisible();
    await page
      .getByRole('combobox', { name: /プロファイル|Profile/ })
      .selectOption('vp_e2e');
    await page
      .getByRole('textbox', { name: /合成テキスト|Synthesis text/ })
      .fill('テスト合成です');
    await page.getByRole('checkbox', { name: /同期実行|Synchronous/ }).check();
    await page.getByRole('button', { name: /^合成$|^Synthesize$/ }).click();

    // Audio player appears with the SAS URL.
    const player = page.getByTestId('audio-player');
    await expect(player).toBeVisible({ timeout: 10_000 });
    const src = await player.getAttribute('src');
    expect(src).toContain('outputs/job_synth_1.wav');
  });
});
