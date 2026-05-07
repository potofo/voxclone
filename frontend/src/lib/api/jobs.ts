import { apiClient } from './client';

export type JobStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled';

export type JobType = 'create_profile' | 'synthesize' | 'clone';

export interface JobListItem {
  id: string;
  type: JobType;
  status: JobStatus;
  created_at: string;
}

export interface JobDetail extends JobListItem {
  progress: number | null;
  started_at: string | null;
  finished_at: string | null;
  params_json: Record<string, unknown>;
  result_json: Record<string, unknown> | null;
  error_json: { code?: string; detail?: string } | null;
}

export async function listJobs(): Promise<JobListItem[]> {
  const { data } = await apiClient().get<JobListItem[]>('/jobs');
  return data;
}

export async function getJob(id: string): Promise<JobDetail> {
  const { data } = await apiClient().get<JobDetail>(`/jobs/${id}`);
  return data;
}

export async function cancelJob(id: string): Promise<JobDetail> {
  const { data } = await apiClient().post<JobDetail>(`/jobs/${id}/cancel`);
  return data;
}

export interface SynthesizePayload {
  profile_id: string;
  text: string;
  language?: 'Auto' | 'Japanese' | 'English' | 'Chinese' | 'Korean';
  async_mode?: boolean;
}

export interface SynthesizeAsyncResponse {
  job_id: string;
  status_url: string;
  stream_url: string;
  status: JobStatus;
}

export interface SynthesizeSyncResponse extends SynthesizeAsyncResponse {
  sas_url: string;
  expires_in_minutes: number;
}

export type SynthesizeResponse =
  | SynthesizeAsyncResponse
  | SynthesizeSyncResponse;

export async function synthesize(
  payload: SynthesizePayload,
): Promise<SynthesizeResponse> {
  const form = new FormData();
  form.append('profile_id', payload.profile_id);
  form.append('text', payload.text);
  if (payload.language) form.append('language', payload.language);
  form.append('async_mode', payload.async_mode === false ? 'false' : 'true');
  const { data } = await apiClient().post<SynthesizeResponse>(
    '/voices/synthesize',
    form,
  );
  return data;
}

export interface ClonePayload {
  ref_audio: File;
  ref_text: string;
  text: string;
  language?: 'Auto' | 'Japanese' | 'English' | 'Chinese' | 'Korean';
  x_vector_only?: boolean;
  async_mode?: boolean;
}

export async function cloneVoice(
  payload: ClonePayload,
): Promise<SynthesizeResponse> {
  const form = new FormData();
  form.append('ref_audio', payload.ref_audio);
  form.append('ref_text', payload.ref_text);
  form.append('text', payload.text);
  if (payload.language) form.append('language', payload.language);
  form.append(
    'x_vector_only',
    payload.x_vector_only ? 'true' : 'false',
  );
  form.append('async_mode', payload.async_mode === false ? 'false' : 'true');
  const { data } = await apiClient().post<SynthesizeResponse>(
    '/voices/clone',
    form,
  );
  return data;
}

export function isSyncSynthesizeResponse(
  resp: SynthesizeResponse,
): resp is SynthesizeSyncResponse {
  return 'sas_url' in resp;
}
