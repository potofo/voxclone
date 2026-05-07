import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button } from './Button';

export interface TermsModalProps {
  open: boolean;
  onAgree: () => void;
  onDecline: () => void;
}

/**
 * Consent dialog shown before any reference-audio upload (Requirement 8.6).
 * Implemented as an accessible modal with focus management and an explicit
 * checkbox to confirm the user has read the terms.
 */
export function TermsModal({ open, onAgree, onDecline }: TermsModalProps) {
  const { t } = useTranslation();
  const [agreed, setAgreed] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (open) {
      setAgreed(false);
      dialogRef.current?.focus();
    }
  }, [open]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="terms-heading"
      tabIndex={-1}
      ref={dialogRef}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 px-4"
    >
      <div className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-xl">
        <h2 id="terms-heading" className="text-lg font-semibold">
          {t('terms.title')}
        </h2>
        <p className="mt-3 text-sm text-slate-700">{t('terms.body')}</p>
        <label className="mt-4 flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(e) => setAgreed(e.target.checked)}
            className="mt-1 h-4 w-4"
          />
          <span>{t('terms.checkbox')}</span>
        </label>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="secondary" onClick={onDecline}>
            {t('terms.decline')}
          </Button>
          <Button disabled={!agreed} onClick={onAgree}>
            {t('terms.agree')}
          </Button>
        </div>
      </div>
    </div>
  );
}
