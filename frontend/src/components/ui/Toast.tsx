import { create } from 'zustand';

export interface ToastEntry {
  id: number;
  type: 'info' | 'success' | 'error';
  message: string;
}

interface ToastStore {
  toasts: ToastEntry[];
  push: (toast: Omit<ToastEntry, 'id'>) => number;
  dismiss: (id: number) => void;
}

let nextId = 1;

export const useToastStore = create<ToastStore>((set) => ({
  toasts: [],
  push: (toast) => {
    const id = nextId++;
    set((s) => ({ toasts: [...s.toasts, { id, ...toast }] }));
    setTimeout(() => {
      set((s) => ({ toasts: s.toasts.filter((tt) => tt.id !== id) }));
    }, 5000);
    return id;
  },
  dismiss: (id) =>
    set((s) => ({ toasts: s.toasts.filter((tt) => tt.id !== id) })),
}));

const TONE: Record<ToastEntry['type'], string> = {
  info: 'bg-slate-900 text-white',
  success: 'bg-emerald-600 text-white',
  error: 'bg-red-600 text-white',
};

export function ToastViewport() {
  const toasts = useToastStore((s) => s.toasts);
  return (
    <div
      aria-live="polite"
      role="region"
      data-testid="toast-viewport"
      className="pointer-events-none fixed bottom-4 right-4 z-50 flex flex-col gap-2"
    >
      {toasts.map((tt) => (
        <div
          key={tt.id}
          role={tt.type === 'error' ? 'alert' : 'status'}
          className={`pointer-events-auto rounded px-4 py-2 text-sm shadow ${TONE[tt.type]}`}
        >
          {tt.message}
        </div>
      ))}
    </div>
  );
}
