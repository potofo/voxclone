import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

const ACCEPTED_EXTENSIONS = new Set(['.wav', '.mp3', '.flac', '.m4a', '.ogg']);
const MAX_AUDIO_BYTES = 20 * 1024 * 1024;

export interface AudioDropzoneProps {
  value: File | null;
  onChange: (file: File | null) => void;
  onError?: (message: string) => void;
}

function extensionOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot >= 0 ? name.slice(dot).toLowerCase() : '';
}

export function AudioDropzone({ value, onChange, onError }: AudioDropzoneProps) {
  const { t } = useTranslation();
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  const acceptFile = useCallback(
    (file: File | null) => {
      if (!file) {
        onChange(null);
        return;
      }
      const ext = extensionOf(file.name);
      if (!ACCEPTED_EXTENSIONS.has(ext)) {
        onError?.(t('profileCreate.fileTypeUnsupported') ?? 'unsupported');
        return;
      }
      if (file.size > MAX_AUDIO_BYTES) {
        onError?.(t('profileCreate.fileTooLarge') ?? 'too large');
        return;
      }
      onChange(file);
    },
    [onChange, onError, t],
  );

  return (
    <div
      role="button"
      tabIndex={0}
      data-testid="audio-dropzone"
      aria-label={t('profileCreate.dropOrClick') ?? 'Drop audio file'}
      data-dragging={isDragging || undefined}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          inputRef.current?.click();
        }
      }}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        acceptFile(e.dataTransfer.files[0] ?? null);
      }}
      className={`flex h-32 cursor-pointer items-center justify-center rounded-lg border-2 border-dashed px-4 text-center text-sm transition ${
        isDragging
          ? 'border-brand bg-brand/5'
          : 'border-slate-300 bg-slate-50 hover:border-brand'
      }`}
    >
      <input
        ref={inputRef}
        type="file"
        accept={Array.from(ACCEPTED_EXTENSIONS).join(',')}
        className="sr-only"
        onChange={(e) => acceptFile(e.target.files?.[0] ?? null)}
      />
      {value ? (
        <span className="font-medium">{value.name}</span>
      ) : (
        <span className="text-slate-600">
          {t('profileCreate.dropOrClick')}
        </span>
      )}
    </div>
  );
}

export { ACCEPTED_EXTENSIONS as ACCEPTED_AUDIO_EXTENSIONS, MAX_AUDIO_BYTES };
