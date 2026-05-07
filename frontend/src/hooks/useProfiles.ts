import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
  type UseQueryOptions,
} from '@tanstack/react-query';

import {
  createProfileFromAudio,
  deleteProfile,
  getProfile,
  getProfileDownloadUrl,
  listProfiles,
  uploadProfile,
  type CreateFromAudioPayload,
  type DownloadSasResponse,
  type UploadProfilePayload,
  type VoiceProfile,
  type VoiceProfileWithSas,
} from '@/lib/api/profiles';

export const profileQueryKeys = {
  all: ['voice-profiles'] as const,
  detail: (id: string) => ['voice-profiles', id] as const,
  download: (id: string) => ['voice-profiles', id, 'download'] as const,
};

export function useProfiles(
  options?: Omit<
    UseQueryOptions<VoiceProfile[], Error, VoiceProfile[], readonly string[]>,
    'queryKey' | 'queryFn'
  >,
) {
  return useQuery({
    queryKey: profileQueryKeys.all,
    queryFn: listProfiles,
    ...options,
  });
}

export function useProfile(id: string | null | undefined) {
  return useQuery({
    queryKey: id ? profileQueryKeys.detail(id) : ['voice-profiles', 'noop'],
    queryFn: () => getProfile(id as string),
    enabled: typeof id === 'string' && id.length > 0,
  });
}

/** Wrap a mutation so the listing query is invalidated on success. */
function useInvalidatingMutation<TData, TVariables>(
  mutationFn: (vars: TVariables) => Promise<TData>,
  caller: UseMutationOptions<TData, Error, TVariables> | undefined,
) {
  const queryClient = useQueryClient();
  type SuccessArgs = Parameters<
    NonNullable<UseMutationOptions<TData, Error, TVariables>['onSuccess']>
  >;
  return useMutation<TData, Error, TVariables>({
    mutationFn,
    ...caller,
    onSuccess: (...args: SuccessArgs) => {
      void queryClient.invalidateQueries({ queryKey: profileQueryKeys.all });
      caller?.onSuccess?.(...args);
    },
  });
}

export function useDeleteProfile(
  options?: UseMutationOptions<void, Error, string>,
) {
  return useInvalidatingMutation<void, string>(
    (id: string) => deleteProfile(id),
    options,
  );
}

export function useCreateProfileFromAudio(
  options?: UseMutationOptions<
    VoiceProfileWithSas,
    Error,
    CreateFromAudioPayload
  >,
) {
  return useInvalidatingMutation<VoiceProfileWithSas, CreateFromAudioPayload>(
    createProfileFromAudio,
    options,
  );
}

export function useUploadProfile(
  options?: UseMutationOptions<
    VoiceProfileWithSas,
    Error,
    UploadProfilePayload
  >,
) {
  return useInvalidatingMutation<VoiceProfileWithSas, UploadProfilePayload>(
    uploadProfile,
    options,
  );
}

export async function fetchProfileDownloadUrl(
  id: string,
): Promise<DownloadSasResponse> {
  return getProfileDownloadUrl(id);
}
