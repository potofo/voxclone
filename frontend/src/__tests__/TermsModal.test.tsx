import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '@/i18n';
import { TermsModal } from '@/components/ui/TermsModal';

beforeEach(async () => {
  await i18n.changeLanguage('ja');
});

describe('TermsModal', () => {
  it('hides when open is false', () => {
    render(
      <TermsModal open={false} onAgree={() => undefined} onDecline={() => undefined} />,
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('disables Agree button until checkbox is ticked', async () => {
    const onAgree = vi.fn();
    render(
      <TermsModal open onAgree={onAgree} onDecline={() => undefined} />,
    );
    const agree = screen.getByRole('button', { name: /同意してアップロード/ });
    expect(agree).toBeDisabled();
    await userEvent.click(screen.getByRole('checkbox'));
    expect(agree).not.toBeDisabled();
    await userEvent.click(agree);
    expect(onAgree).toHaveBeenCalledOnce();
  });

  it('calls onDecline when Decline is clicked', async () => {
    const onDecline = vi.fn();
    render(
      <TermsModal open onAgree={() => undefined} onDecline={onDecline} />,
    );
    await userEvent.click(screen.getByRole('button', { name: /キャンセル/ }));
    expect(onDecline).toHaveBeenCalledOnce();
  });
});
