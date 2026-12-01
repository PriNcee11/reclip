// Typed calls to the ReClip API. The types come from FastAPI's OpenAPI schema
// (npm run api-types), so a change in the Python models shows up here as a
// TypeScript error instead of a bug in the browser.
import type { components } from './api-schema';

type Schemas = components['schemas'];
export type Info = Schemas['InfoOut'];
export type Format = Schemas['Format'];
export type Job = Schemas['JobView'] & { thumbnail?: string; uploader?: string; duration?: number | null };
export type Progress = Schemas['Progress'];
export type HistoryEntry = {
  url: string;
  title?: string;
  format?: string;
  at?: string;
  thumbnail?: string;
  uploader?: string;
  duration?: number | null;
};
export type Downloaded = { at?: string; format?: string };

/** Every error from the API comes as {"error": "..."}; network failures too. */
export class ApiError extends Error {}

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, body === undefined ? undefined : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  let data: unknown;
  try {
    data = await res.json();
  } catch {
    throw new ApiError(`ReClip answered ${res.status}`);
  }
  if (!res.ok || (data && typeof data === 'object' && 'error' in data)) {
    throw new ApiError(String((data as { error?: string }).error ?? `ReClip answered ${res.status}`));
  }
  return data as T;
}

export const api = {
  info: (url: string) => call<Info>('/api/info', { url }),
  expand: (url: string) => call<Schemas['UrlsOut']>('/api/expand', { url }).then(d => d.urls),
  playlist: (url: string) => call<Schemas['UrlsOut']>('/api/playlist', { url }).then(d => d.urls),
  history: (limit: number, offset: number) =>
    call<{ entries: HistoryEntry[]; total: number }>(`/api/history?limit=${limit}&offset=${offset}`),
  download: (body: {
    url: string;
    format: 'video' | 'audio';
    format_id: string | null;
    title: string;
    thumbnail: string;
    uploader: string;
    duration: number | null | undefined;
    headers: Record<string, string>;
    source: 'web';
  }) => call<Schemas['JobOut']>('/api/download', body).then(d => d.job_id),
  fileUrl: (jobId: string) => `/api/file/${encodeURIComponent(jobId)}`,
};

/**
 * Live job list over Server-Sent Events. EventSource reconnects by itself when
 * the connection drops (server restart, Wi-Fi), so there is no retry loop here.
 */
export function watchJobs(onJobs: (jobs: Job[]) => void, onState?: (live: boolean) => void): () => void {
  const source = new EventSource('/api/jobs/events');
  source.addEventListener('jobs', e => onJobs(JSON.parse((e as MessageEvent).data).jobs));
  source.onopen = () => onState?.(true);
  source.onerror = () => onState?.(false);
  return () => source.close();
}
