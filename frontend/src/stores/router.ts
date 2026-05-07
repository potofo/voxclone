import { create } from 'zustand';

export type AppRoute =
  | { name: 'signin' }
  | { name: 'callback' }
  | { name: 'dashboard' }
  | { name: 'profiles' }
  | { name: 'profile-create' }
  | { name: 'profile-upload' }
  | { name: 'profile-detail'; profileId: string }
  | { name: 'synthesize'; profileId?: string }
  | { name: 'clone' }
  | { name: 'jobs' }
  | { name: 'job-detail'; jobId: string }
  | { name: 'settings' };

export interface RouterState {
  route: AppRoute;
  navigate: (route: AppRoute) => void;
}

function routeFromPath(): AppRoute {
  if (typeof window === 'undefined') return { name: 'signin' };
  const path = window.location.pathname;
  if (path.startsWith('/auth/callback')) return { name: 'callback' };
  if (path === '/' || path === '/dashboard') return { name: 'dashboard' };
  if (path === '/profiles') return { name: 'profiles' };
  if (path === '/profiles/new') return { name: 'profile-create' };
  if (path === '/profiles/upload') return { name: 'profile-upload' };
  const profileMatch = /^\/profiles\/([^/]+)$/.exec(path);
  if (profileMatch?.[1]) {
    return { name: 'profile-detail', profileId: profileMatch[1] };
  }
  if (path === '/synthesize') return { name: 'synthesize' };
  if (path === '/clone') return { name: 'clone' };
  if (path === '/jobs') return { name: 'jobs' };
  const jobMatch = /^\/jobs\/([^/]+)$/.exec(path);
  if (jobMatch?.[1]) return { name: 'job-detail', jobId: jobMatch[1] };
  if (path === '/settings') return { name: 'settings' };
  return { name: 'dashboard' };
}

export function pathForRoute(route: AppRoute): string {
  switch (route.name) {
    case 'signin':
      return '/signin';
    case 'callback':
      return '/auth/callback';
    case 'dashboard':
      return '/';
    case 'profiles':
      return '/profiles';
    case 'profile-create':
      return '/profiles/new';
    case 'profile-upload':
      return '/profiles/upload';
    case 'profile-detail':
      return `/profiles/${route.profileId}`;
    case 'synthesize':
      return route.profileId
        ? `/synthesize?profile=${encodeURIComponent(route.profileId)}`
        : '/synthesize';
    case 'clone':
      return '/clone';
    case 'jobs':
      return '/jobs';
    case 'job-detail':
      return `/jobs/${route.jobId}`;
    case 'settings':
      return '/settings';
  }
}

export const useRouterStore = create<RouterState>((set) => ({
  route: routeFromPath(),
  navigate: (route: AppRoute) => {
    if (typeof window !== 'undefined') {
      window.history.pushState(null, '', pathForRoute(route));
    }
    set({ route });
  },
}));

if (typeof window !== 'undefined') {
  window.addEventListener('popstate', () => {
    useRouterStore.setState({ route: routeFromPath() });
  });
}
