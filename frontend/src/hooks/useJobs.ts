import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from '@tanstack/react-query';

import {
  cancelJob,
  getJob,
  listJobs,
  type JobDetail,
  type JobListItem,
} from '@/lib/api/jobs';

export const jobQueryKeys = {
  all: ['jobs'] as const,
  detail: (id: string) => ['jobs', id] as const,
};

export function useJobs() {
  return useQuery({
    queryKey: jobQueryKeys.all,
    queryFn: listJobs,
  });
}

export function useJob(id: string | null | undefined) {
  return useQuery({
    queryKey: id ? jobQueryKeys.detail(id) : ['jobs', 'noop'],
    queryFn: () => getJob(id as string),
    enabled: typeof id === 'string' && id.length > 0,
    refetchInterval: (query) => {
      const data = query.state.data as JobDetail | undefined;
      if (!data) return 2_000;
      if (data.status === 'pending' || data.status === 'running') {
        return 2_000;
      }
      return false;
    },
  });
}

export function useCancelJob(
  options?: UseMutationOptions<JobDetail, Error, string>,
) {
  const queryClient = useQueryClient();
  type SuccessArgs = Parameters<
    NonNullable<UseMutationOptions<JobDetail, Error, string>['onSuccess']>
  >;
  return useMutation<JobDetail, Error, string>({
    mutationFn: (id: string) => cancelJob(id),
    ...options,
    onSuccess: (...args: SuccessArgs) => {
      const id = args[1];
      void queryClient.invalidateQueries({ queryKey: jobQueryKeys.all });
      void queryClient.invalidateQueries({
        queryKey: jobQueryKeys.detail(id),
      });
      options?.onSuccess?.(...args);
    },
  });
}

export type JobsLoadingResult = ReturnType<typeof useJobs>;
export type JobItems = JobListItem[];
