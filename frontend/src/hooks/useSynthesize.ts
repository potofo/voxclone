import { useMutation, type UseMutationOptions } from '@tanstack/react-query';

import {
  cloneVoice,
  synthesize,
  type ClonePayload,
  type SynthesizePayload,
  type SynthesizeResponse,
} from '@/lib/api/jobs';

export function useSynthesize(
  options?: UseMutationOptions<SynthesizeResponse, Error, SynthesizePayload>,
) {
  return useMutation<SynthesizeResponse, Error, SynthesizePayload>({
    mutationFn: synthesize,
    ...options,
  });
}

export function useCloneVoice(
  options?: UseMutationOptions<SynthesizeResponse, Error, ClonePayload>,
) {
  return useMutation<SynthesizeResponse, Error, ClonePayload>({
    mutationFn: cloneVoice,
    ...options,
  });
}
