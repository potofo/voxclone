import { apiClient } from './client';

export type ProfileSource = 'generated' | 'uploaded';

export interface VoiceProfile {
  id: string;
  name: string;
  source: ProfileSource;
  x_vector_only: boolean;
  ref_text: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface VoiceProfileWithSas extends VoiceProfile {
  sas_url: string;
  job_id?: string;
  status_url?: string;
}

export interface DownloadSasResponse {
  sas_url: string;
  expires_in_minutes: number;
}

export async function listProfiles(): Promise<VoiceProfile[]> {
  const { data } = await apiClient().get<VoiceProfile[]>('/voices/profiles');
  return data;
}

export async function getProfile(id: string): Promise<VoiceProfile> {
  const { data } = await apiClient().get<VoiceProfile>(`/voices/profiles/${id}`);
  return data;
}

export async function getProfileDownloadUrl(
  id: string,
): Promise<DownloadSasResponse> {
  const { data } = await apiClient().get<DownloadSasResponse>(
    `/voices/profiles/${id}/download`,
  );
  return data;
}

export async function deleteProfile(id: string): Promise<void> {
  await apiClient().delete(`/voices/profiles/${id}`);
}

export interface CreateFromAudioPayload {
  ref_audio: File;
  ref_text: string;
  x_vector_only: boolean;
  name?: string | undefined;
}

export async function createProfileFromAudio(
  payload: CreateFromAudioPayload,
): Promise<VoiceProfileWithSas> {
  const form = new FormData();
  form.append('ref_audio', payload.ref_audio);
  form.append('ref_text', payload.ref_text);
  form.append('x_vector_only', payload.x_vector_only ? 'true' : 'false');
  if (payload.name) form.append('name', payload.name);
  const { data } = await apiClient().post<VoiceProfileWithSas>(
    '/voices/profiles',
    form,
  );
  return data;
}

export interface UploadProfilePayload {
  pt_file: File;
  name?: string | undefined;
}

export async function uploadProfile(
  payload: UploadProfilePayload,
): Promise<VoiceProfileWithSas> {
  const form = new FormData();
  form.append('pt_file', payload.pt_file);
  if (payload.name) form.append('name', payload.name);
  const { data } = await apiClient().post<VoiceProfileWithSas>(
    '/voices/profiles/upload',
    form,
  );
  return data;
}
