// Small text helpers, same behavior as the old page.
import type { Progress } from './api';

export function parseUrls(text: string): string[] {
  return [...new Set(text.split(/[\s,]+/).map(u => u.trim()).filter(u => u.startsWith('http')))];
}

export function isTweet(url: string): boolean {
  return /^https?:\/\/(www\.|mobile\.)?(twitter|x|fxtwitter|vxtwitter|fixupx|fixvx)\.com\/[^/]+\/status\/\d+/i.test(url);
}

export function fmtDur(s: number | null | undefined): string {
  if (!s) return '';
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return `${m}:${sec.toString().padStart(2, '0')}`;
}

/** "today at 18:05" / "on 12 Oct" / "on 12 Oct 2025" */
export function fmtWhen(iso: string | undefined): string {
  const d = new Date(iso ?? '');
  if (isNaN(d.getTime())) return '';
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
    return 'today at ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  }
  const opts: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' };
  if (d.getFullYear() !== now.getFullYear()) opts.year = 'numeric';
  return 'on ' + d.toLocaleDateString(undefined, opts);
}

export function friendlyError(err: string): string {
  if (err.includes('Unsupported URL')) return 'This URL is not supported';
  if (err.includes('Video unavailable')) return 'Video is unavailable or private';
  if (err.includes('Private video')) return 'This video is private';
  if (err.includes('No video could be found')) return 'This post has no video';
  if (err.includes('HTTP Error 403')) return 'Access denied by the platform';
  if (err.includes('HTTP Error 404')) return 'Video not found';
  if (err.includes('copyright')) return 'Video blocked due to copyright';
  if (err.includes('geo')) return 'Video not available in your region';
  if (err.includes('timed out') || err.includes('Timed out')) return 'Request timed out — try again';
  if (err.includes('network') || err.includes('Network')) return 'Network error — check your connection';
  return err.length > 80 ? err.slice(0, 80) + '...' : err;
}

/** "45% · 3.2 MB/s · 2:10" (same as the extension's popup) */
export function progressText(p: Progress | null | undefined): string {
  if (!p) return '';
  const out: string[] = [];
  if (p.percent != null) out.push(`${Math.floor(p.percent)}%`);
  if (p.part > 1) out.push(`part ${p.part}`);
  if (p.speed) out.push(p.speed >= 1048576 ? `${(p.speed / 1048576).toFixed(1)} MB/s` : `${Math.round(p.speed / 1024)} KB/s`);
  if (p.eta != null && p.percent != null && p.percent < 100) {
    const m = Math.floor(p.eta / 60);
    out.push(m >= 60 ? `${Math.floor(m / 60)}h${String(m % 60).padStart(2, '0')}` : `${m}:${String(p.eta % 60).padStart(2, '0')}`);
  }
  if (!out.length && p.bytes) out.push(`${(p.bytes / 1048576).toFixed(0)} MB`);
  return out.join(' · ');
}
