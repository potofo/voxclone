import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import i18n from '@/i18n';
import { CharCounter } from '@/components/ui/CharCounter';

beforeEach(async () => {
  await i18n.changeLanguage('ja');
});

describe('CharCounter', () => {
  it('renders current/max in localized format', () => {
    render(<CharCounter current={42} max={500} />);
    expect(screen.getByTestId('char-counter')).toHaveTextContent('42/500');
  });

  it('uses warning tone at 90 % of the limit', () => {
    render(<CharCounter current={450} max={500} />);
    expect(screen.getByTestId('char-counter').className).toContain('amber');
  });

  it('uses red tone at or above the limit', () => {
    render(<CharCounter current={510} max={500} />);
    expect(screen.getByTestId('char-counter').className).toContain('red');
  });
});
