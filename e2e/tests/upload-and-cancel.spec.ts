import { expect, test } from '@playwright/test';

/**
 * .pt upload → synthesize → SSE progress → cancel.
 */
test.describe('upload and cancel', () => {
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

    await page.route('**/api/voices/profiles/upload', async (route) => {
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'vp_upload',
          name: 'Uploaded',
          source: 'uploaded',
          x_vector_only: false,
          ref_text: '',
          size_bytes: 4096,
          sha256: 'a',
          created_at: new Date().toISOString(),
          sas_url: 'https://stub.local/profiles/vp_upload?sig=stub',
        }),
      });
    });

    await page.route('**/api/voices/synthesize', async (route) =>
      route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({
          job_id: 'job_long_1',
          status_url: '/jobs/job_long_1',
          stream_url: '/jobs/job_long_1/stream',
          status: 'pending',
        }),
      }),
    );

    await page.route('**/api/jobs/job_long_1', async (route) => {
      const body = {
        id: 'job_long_1',
        type: 'synthesize',
        status: 'running',
        progress: 0.5,
        created_at: new Date().toISOString(),
        started_at: new Date().toISOString(),
        finished_at: null,
        params_json: { text_length: 1000 },
        result_json: null,
        error_json: null,
      };
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(body),
      });
    });

    await page.route('**/api/jobs/job_long_1/cancel', async (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 'job_long_1',
          type: 'synthesize',
          status: 'cancelled',
          progress: null,
          created_at: new Date().toISOString(),
          started_at: new Date().toISOString(),
          finished_at: new Date().toISOString(),
          params_json: {},
          result_json: null,
          error_json: null,
        }),
      }),
    );
  });

  test('user uploads a .pt file, kicks off async synth, then cancels', async ({
    page,
  }) => {
    await page.goto('/auth/callback');
    await page.getByRole('button', { name: /プロファイル|Profiles/ }).click();
    await page.getByRole('button', { name: /\.pt をアップロード|Upload \.pt/ }).click();

    const ptInput = page.locator('input[type="file"]').first();
    await ptInput.setInputFiles({
      name: 'voice.pt',
      mimeType: 'application/octet-stream',
      buffer: Buffer.from('mock-pt-bytes'),
    });
    await page.getByRole('button', { name: /^アップロード$|^Upload$/ }).click();

    // Detail page can be skipped; navigate to synth.
    await page.getByRole('button', { name: /合成$|Synthesize$/ }).first().click();
    await page
      .getByRole('combobox', { name: /プロファイル|Profile/ })
      .selectOption('vp_upload');
    await page
      .getByRole('textbox', { name: /合成テキスト|Synthesis text/ })
      .fill('a'.repeat(500));
    await page.getByRole('button', { name: /^合成$|^Synthesize$/ }).click();

    // 202 returns a job_id; click the link to navigate to job-detail.
    await page.getByRole('button', { name: /\/jobs\/job_long_1/ }).click();
    await expect(page.getByRole('progressbar')).toBeVisible();
    await expect(page.getByTestId('job-status')).toHaveText('running');

    // Confirm cancel via the browser dialog.
    page.once('dialog', (dialog) => dialog.accept());
    await page.getByRole('button', { name: /キャンセル|Cancel/ }).first().click();
    await expect(page.getByTestId('job-status')).toHaveText(/cancelled/);
  });
});
