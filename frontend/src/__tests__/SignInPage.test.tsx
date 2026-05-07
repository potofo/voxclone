import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { I18nextProvider } from 'react-i18next';
import { describe, expect, it, vi } from 'vitest';

import i18n from '@/i18n';
import { SignInPage } from '@/pages/SignInPage';

function renderWithI18n(node: React.ReactNode) {
  return render(<I18nextProvider i18n={i18n}>{node}</I18nextProvider>);
}

describe('SignInPage', () => {
  it('renders the heading and Entra ID action', async () => {
    await i18n.changeLanguage('ja');
    renderWithI18n(<SignInPage onLogin={() => undefined} />);
    expect(
      screen.getByRole('heading', { name: /Qwen3-TTS/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: /Entra ID でサインイン/ }),
    ).toBeInTheDocument();
  });

  it('switches copy when language toggles to English', async () => {
    await i18n.changeLanguage('en');
    renderWithI18n(<SignInPage onLogin={() => undefined} />);
    expect(
      screen.getByRole('button', { name: /Sign in with Entra ID/i }),
    ).toBeInTheDocument();
    await i18n.changeLanguage('ja');
  });

  it('invokes onLogin when the action is pressed', async () => {
    await i18n.changeLanguage('ja');
    const onLogin = vi.fn();
    renderWithI18n(<SignInPage onLogin={onLogin} />);
    await userEvent.click(
      screen.getByRole('button', { name: /Entra ID でサインイン/ }),
    );
    expect(onLogin).toHaveBeenCalledOnce();
  });
});
