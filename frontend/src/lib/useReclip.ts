// The page's state and actions, as a Vue composable (the closest thing to a
// Symfony service): components only render what is here and call its actions.
import { computed, reactive, ref } from 'vue';
import { api, ApiError, watchJobs, type Downloaded, type Format, type Job, type Progress } from './api';
import { isTweet, parseUrls } from './format';

export type Status = 'loading' | 'info-error' | 'ready' | 'queued' | 'downloading' | 'done' | 'error' | 'history';
export type Kind = 'todo' | 'seen' | 'active' | 'done' | 'failed';
export type MediaFormat = 'video' | 'audio';

export interface Card {
  key: number; // stable id: v-for key and DOM id
  // Where the card sits. It never moves: new links go on top (newest batch first,
  // paste order inside it), the server's history below.
  section: 'top' | 'history';
  batch: number;
  pos: number;
  url: string;
  status: Status;
  title?: string;
  thumbnail?: string;
  uploader?: string;
  duration?: number | null;
  formats?: Format[];
  selectedFormatId?: string | null;
  downloaded?: Downloaded | null;
  error?: string | null;
  format?: MediaFormat; // the one it was queued with
  queuedAt?: number;
  jobId?: string;
  progress?: Progress | null;
  filename?: string | null;
  headers?: Record<string, string>;
  remote?: boolean; // started elsewhere (extension, another tab): not saved by itself
  source?: string; // who started it: "web" or "extension"
  compact?: boolean;
  cleared?: boolean;
}

const MAX_PARALLEL = 2; // downloads this page runs at once; the rest wait queued
const HISTORY_PAGE = 50;
const RECENT_MS = 6 * 3600 * 1000; // finished jobs from elsewhere shown while this recent

export const KINDS: Record<Kind, (c: Card) => boolean> = {
  todo: c => c.status === 'ready' && !c.downloaded,
  seen: c => c.status === 'ready' && !!c.downloaded,
  active: c => c.status === 'queued' || c.status === 'downloading',
  done: c => c.status === 'done',
  failed: c => c.status === 'error' || c.status === 'info-error',
};

export function useReclip() {
  const cards = reactive<Card[]>([]); // append-only
  const format = ref<MediaFormat>('video');
  const fetching = ref(false);
  const historyLeft = ref(0);
  const live = ref(true);

  let keySeq = 0;
  let batchSeq = 0;
  let queueSeq = 0;
  let historyLoaded = 0;
  let startsInFlight = 0;
  let pendingJobs: Job[] | null = null;
  const seenJobs = new Set<string>(); // every job id this page knows, retried ones included
  let stopWatching: (() => void) | null = null;

  function addCard(fields: Omit<Card, 'key'>): Card {
    const n = cards.push({ key: ++keySeq, ...fields });
    return cards[n - 1]!; // the reactive proxy: changes to it re-render
  }

  // This session's cards (newest batch first) and, below, the server's history
  const topCards = computed(() =>
    cards.filter(c => !c.cleared && c.section === 'top').sort((a, b) => b.batch - a.batch || a.pos - b.pos),
  );
  const pastCards = computed(() =>
    cards.filter(c => !c.cleared && c.section === 'history').sort((a, b) => a.pos - b.pos),
  );
  const visible = computed(() => [...topCards.value, ...pastCards.value]);

  // Short-lived messages in the corner (toasts): a file saved, a download failed
  const notices = reactive<{ id: number; kind: 'success' | 'error'; text: string }[]>([]);
  let noticeSeq = 0;
  function notify(kind: 'success' | 'error', text: string) {
    const id = ++noticeSeq;
    notices.push({ id, kind, text });
    setTimeout(() => {
      const i = notices.findIndex(n => n.id === id);
      if (i >= 0) notices.splice(i, 1);
    }, 4000);
  }

  const counts = computed(() => {
    const shown = cards.filter(c => !c.cleared);
    return Object.fromEntries(
      (Object.keys(KINDS) as Kind[]).map(k => [k, shown.filter(KINDS[k]).length]),
    ) as Record<Kind, number>;
  });

  // The bar shows up once this session has cards (the history alone needs none)
  const showBar = computed(() => cards.some(c => !c.cleared && c.status !== 'history'));
  const loading = computed(() => cards.some(c => c.status === 'loading'));
  const canClear = computed(() => cards.some(c => !c.cleared && (c.status === 'done' || c.status === 'info-error')));

  const queued = computed(() =>
    cards.filter(c => c.status === 'queued').sort((a, b) => (a.queuedAt ?? 0) - (b.queuedAt ?? 0)),
  );

  function queuePosition(card: Card): number {
    return queued.value.indexOf(card) + 1;
  }

  function flash(card: Card, scroll: boolean) {
    const el = document.getElementById(`card-${card.key}`);
    if (!el) return;
    if (scroll) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    el.classList.remove('flash');
    void el.offsetWidth; // restart the animation
    el.classList.add('flash');
  }

  function jumpTo(kind: Kind) {
    const card = visible.value.find(KINDS[kind]);
    if (card) flash(card, true);
  }

  /** Fetch the links in `text` into new cards (on top). Returns the new cards. */
  async function go(text: string): Promise<Card[]> {
    // Links that already have a card (unless it failed or was cleared) are not
    // fetched again: their card blinks instead, so the paste isn't silently dropped.
    const known = new Map<string, Card>();
    for (const c of cards) {
      if (c.status !== 'info-error' && c.status !== 'history' && !c.cleared) known.set(c.url, c);
    }
    const parsed = parseUrls(text);
    const urls = parsed.filter(u => !known.has(u));
    parsed.filter(u => known.has(u)).forEach((u, n) => flash(known.get(u)!, n === 0 && !urls.length));
    if (!urls.length) return [];

    fetching.value = true;
    try {
      // X posts with several videos: one card per video
      const expanded: string[] = [];
      for (const u of urls) {
        if (isTweet(u) && !/\/(video|photo)\/\d+/.test(u)) {
          try {
            const list = await api.expand(u);
            if (list.length > 1) {
              expanded.push(...list);
              continue;
            }
          } catch { /* keep the link as it is */ }
        }
        expanded.push(u);
      }
      // Playlists: one card per video
      const all: string[] = [];
      for (const u of expanded) {
        if (u.includes('list=')) {
          try {
            all.push(...(await api.playlist(u)));
            continue;
          } catch { /* not a playlist after all */ }
        }
        all.push(u);
      }

      const batch = ++batchSeq;
      const made = all.map((url, pos) => addCard({ url, status: 'loading', section: 'top', batch, pos }));
      for (const c of made) {
        try {
          const d = await api.info(c.url);
          Object.assign(c, {
            status: 'ready',
            title: d.title || '',
            thumbnail: d.thumbnail || '',
            duration: d.duration,
            uploader: d.uploader || '',
            formats: d.formats || [],
            selectedFormatId: d.formats?.[0]?.id ?? null,
            downloaded: d.downloaded ?? null,
          });
        } catch (e) {
          Object.assign(c, { status: 'info-error', error: (e as Error).message });
        }
      }
      return made;
    } finally {
      fetching.value = false;
    }
  }

  // --- download queue ---

  function download(card: Card) {
    Object.assign(card, { status: 'queued', format: format.value, queuedAt: ++queueSeq, error: null });
    pump();
  }

  function unqueue(card: Card) {
    if (card.status === 'queued') card.status = 'ready';
  }

  function downloadAll() {
    // Links downloaded before are left out: those need their own "Download again"
    cards.filter(KINDS.todo).forEach(download);
  }

  /** Start queued downloads while there is a free slot; called whenever one ends. */
  function pump() {
    let running = cards.filter(c => c.status === 'downloading').length;
    for (const card of queued.value) {
      if (running >= MAX_PARALLEL) break;
      running++;
      void start(card);
    }
  }

  function finish(card: Card, status: Status, fields: Partial<Card>) {
    Object.assign(card, { status, ...fields });
    pump();
  }

  async function start(card: Card) {
    card.status = 'downloading';
    card.progress = null;
    startsInFlight++;
    try {
      card.jobId = await api.download({
        url: card.url,
        format: card.format ?? 'video',
        format_id: card.selectedFormatId ?? null,
        title: card.title || '',
        thumbnail: card.thumbnail || '',
        uploader: card.uploader || '',
        duration: card.duration,
        headers: card.headers || {},
        source: 'web',
      });
      seenJobs.add(card.jobId);
    } catch (e) {
      finish(card, 'error', { error: e instanceof ApiError ? e.message : 'Lost connection to server' });
    } finally {
      startsInFlight--;
      if (!startsInFlight && pendingJobs) {
        const jobs = pendingJobs;
        pendingJobs = null;
        applyJobs(jobs);
      }
    }
  }

  function save(card: Card) {
    if (!card.jobId) return;
    const a = document.createElement('a');
    a.href = api.fileUrl(card.jobId);
    a.download = card.filename || '';
    a.click();
  }

  function clearFinished() {
    for (const c of cards) if (c.status === 'done' || c.status === 'info-error') c.cleared = true;
  }

  // --- live job list (SSE): progress of ours, and downloads started elsewhere ---

  function applyJobs(jobs: Job[]) {
    // A download of ours may not have its job id on the card yet: wait for it,
    // or it would show up twice (as ours and as one from elsewhere).
    if (startsInFlight) {
      pendingJobs = jobs;
      return;
    }
    const byJob = new Map(cards.filter(c => c.jobId).map(c => [c.jobId!, c]));
    for (const j of [...jobs].reverse()) { // oldest first, so the newest ends up on top
      const card = byJob.get(j.id);
      if (card) {
        follow(card, j);
        continue;
      }
      if (seenJobs.has(j.id)) continue; // an earlier try of a card that was retried
      const ended = j.finished ? Date.parse(j.finished) : NaN;
      if (j.status !== 'downloading' && !(Date.now() - ended < RECENT_MS)) continue;
      seenJobs.add(j.id);
      addCard({
        url: j.url,
        section: 'top',
        batch: ++batchSeq,
        pos: 0,
        status: j.status === 'downloading' ? 'downloading' : j.status === 'done' ? 'done' : 'error',
        remote: true,
        source: j.source,
        jobId: j.id,
        title: j.title || '',
        thumbnail: j.thumbnail || '',
        uploader: j.uploader || '',
        duration: j.duration,
        filename: j.filename,
        error: j.error,
        format: j.format === 'audio' ? 'audio' : 'video',
        headers: j.headers || {},
        progress: j.progress,
      });
    }
  }

  function follow(card: Card, job: Job) {
    if (card.status !== 'downloading') return;
    if (job.status === 'done') {
      finish(card, 'done', { filename: job.filename, progress: null });
      if (!card.remote) { // only this tab's own downloads save by themselves
        save(card);
        notify('success', `Saved ${card.filename || card.title || 'the file'}`);
      }
    } else if (job.status === 'error') {
      finish(card, 'error', { error: job.error, progress: null });
      if (!card.remote) notify('error', `${card.title || 'Download'} failed`);
    } else {
      card.progress = job.progress ?? null;
    }
  }

  // --- history (past downloads, newest first) ---

  async function loadHistory() {
    try {
      const d = await api.history(HISTORY_PAGE, historyLoaded);
      // A download finished meanwhile shifts the pages: skip links already shown
      const shown = new Set(cards.filter(c => c.section === 'history').map(c => c.url));
      for (const e of d.entries) {
        if (shown.has(e.url)) continue;
        addCard({
          url: e.url,
          section: 'history',
          batch: 0,
          pos: keySeq,
          status: 'history',
          compact: true,
          title: e.title || '',
          thumbnail: e.thumbnail || '',
          uploader: e.uploader || '',
          duration: e.duration,
          downloaded: { at: e.at, format: e.format },
        });
      }
      historyLoaded += d.entries.length;
      historyLeft.value = d.total - historyLoaded;
    } catch {
      historyLeft.value = 0;
    }
  }

  /** Links sent as ?url=...&url=... (bookmarklet); with dl=1, download the new ones too. */
  async function fetchSent() {
    const params = new URLSearchParams(location.search);
    const sent = params.getAll('url');
    if (!sent.length) return;
    history.replaceState(null, '', location.pathname);
    const made = await go(sent.join(' '));
    if (params.get('dl') === '1') made.filter(c => c.status === 'ready' && !c.downloaded).forEach(download);
  }

  function startPage() {
    void loadHistory();
    void fetchSent();
    stopWatching = watchJobs(applyJobs, state => (live.value = state));
  }

  function stopPage() {
    stopWatching?.();
  }

  return {
    cards, topCards, pastCards, counts, showBar, loading, canClear, format, fetching, historyLeft, live, notices,
    go, download, unqueue, downloadAll, save, clearFinished, jumpTo, queuePosition, loadHistory,
    startPage, stopPage,
  };
}
