import { useTranslation } from 'react-i18next';

export interface AudioPlayerProps {
  src: string;
  label?: string;
}

export function AudioPlayer({ src, label }: AudioPlayerProps) {
  const { t } = useTranslation();
  return (
    <figure className="space-y-2 rounded border border-slate-200 bg-white p-4">
      <figcaption className="text-sm font-medium">
        {label ?? t('synthesize.playerLabel')}
      </figcaption>
      <audio controls src={src} className="w-full" data-testid="audio-player">
        <track kind="captions" />
      </audio>
      <div className="flex justify-end">
        <a
          href={src}
          download
          className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-3 py-1 text-sm hover:bg-slate-100"
        >
          {t('common.download')}
        </a>
      </div>
    </figure>
  );
}
