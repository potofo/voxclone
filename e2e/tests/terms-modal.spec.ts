import { expect, test } from '@playwright/test';

test.describe('terms-of-use modal (Requirement 8.6)', () => {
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
    await page.route('**/api/voices/profiles', async (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: '[]',
      }),
    );
  });

  test('audio submission is blocked until the terms checkbox is ticked', async ({
    page,
  }) => {
    await page.goto('/auth/callback');
    await page.getByRole('button', { name: /プロファイル|Profiles/ }).click();
    await page.getByRole('button', { name: /音声から作成|Create from audio/ }).click();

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
      .fill('test');
    await page.getByRole('button', { name: /^作成$|^Create$/ }).click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    const agree = dialog.getByRole('button', {
      name: /同意してアップロード|Agree and upload/,
    });
    await expect(agree).toBeDisabled();
    await dialog.getByRole('checkbox').check();
    await expect(agree).toBeEnabled();
  });
});
