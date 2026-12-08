import type { VideoJob } from '../types';

const API_BASE = process.env.EXPO_PUBLIC_API_URL ?? '';

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(`Request failed with status ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function getJobStatus(jobId: string): Promise<VideoJob> {
  return parseJson<VideoJob>(await fetch(`${API_BASE}/api/status/${jobId}`));
}

export async function getMyVideos(accessToken: string): Promise<VideoJob[]> {
  return parseJson<VideoJob[]>(
    await fetch(`${API_BASE}/api/my-videos`, {
      headers: { Authorization: `Bearer ${accessToken}` },
    }),
  );
}
