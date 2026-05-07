import { useTranslation } from 'react-i18next';

import { cn } from '@/lib/utils';

export interface CharCounterProps {
  current: number;
  max: number;
  className?: string;
}

/**
 * Visible character counter that turns amber at 90 % and red at 100 % to
 * satisfy Requirement 11.3 ("visually warn when nearing the limit").
 */
export function CharCounter({ current, max, className }: CharCounterProps) {
  const { t } = useTranslation();
  const ratio = max === 0 ? 0 : current / max;
  const tone =
    ratio >= 1
      ? 'text-red-600 font-semibold'
      : ratio >= 0.9
        ? 'text-amber-600'
        : 'text-slate-500';
  return (
    <span
      data-testid="char-counter"
      aria-live="polite"
      className={cn('text-xs', tone, className)}
    >
      {t('charCount', { current, max })}
    </span>
  );
}
