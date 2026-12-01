<script setup lang="ts">
// The interactive part of the page (Astro "island"): everything below the title.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import SummaryBar from './SummaryBar.vue';
import VideoCard from './VideoCard.vue';
import { useReclip, type Card, type MediaFormat } from '../lib/useReclip';

const r = useReclip();
const text = ref('');
const bookmarklet = ref('#');

async function submit() {
  const value = text.value;
  text.value = '';
  await r.go(value);
}

function onKey(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    void submit();
  }
}

function pick(card: Card, formatId: string) {
  card.selectedFormatId = formatId;
}

const formats: { id: MediaFormat; label: string }[] = [
  { id: 'video', label: 'MP4' },
  { id: 'audio', label: 'MP3' },
];

// Downloads in progress but the live connection is down (EventSource retries alone)
const reconnecting = computed(() => !r.live.value && r.cards.some(c => c.status === 'downloading'));

// Bookmarklet: runs on the page being watched (which may be behind a bot check
// ReClip can't pass), takes the video players there (big iframes, <video>) or,
// if there are none, the page itself, and opens ReClip with them. Plain source
// text (not a function's toString) so the build's minifier can't change it.
function bookmarkletHref(origin: string): string {
  const code = `(()=>{const f=new Set();const a=u=>{if(/^https?:\\/\\//.test(u||''))f.add(u)};`
    + `document.querySelectorAll('iframe').forEach(i=>{const b=i.getBoundingClientRect();`
    + `if(b.width>=200&&b.height>=150){a(i.src);a(i.dataset.src)}});`
    + `document.querySelectorAll('video').forEach(v=>a(v.currentSrc||v.src));`
    + `if(!f.size)f.add(location.href);`
    + `window.open(${JSON.stringify(origin)}+'/?dl=1&'+[...f].map(u=>'url='+encodeURIComponent(u)).join('&'),'_blank')})()`;
  return 'javascript:' + encodeURIComponent(code);
}

onMounted(() => {
  bookmarklet.value = bookmarkletHref(location.origin);
  r.startPage();
});
onBeforeUnmount(r.stopPage);
</script>

<template>
  <textarea v-model="text" placeholder="Paste one or more URLs..." rows="2" @keydown="onKey" />
  <p class="hint">
    Multiple links? Separate with spaces, commas, or newlines.<br>
    Drag <a :href="bookmarklet" title="Drag me to the bookmarks bar" @click.prevent>Send to ReClip</a>
    to your bookmarks bar: on any page, it sends the video players there to ReClip and downloads them.
  </p>

  <div class="controls">
    <div class="pill-group">
      <button
        v-for="f in formats"
        :key="f.id"
        class="pill"
        :class="{ active: r.format.value === f.id }"
        @click="r.format.value = f.id"
      >{{ f.label }}</button>
    </div>
    <button class="fetch-btn" :disabled="r.fetching.value" @click="submit">
      {{ r.fetching.value ? 'Loading...' : 'Fetch' }}
    </button>
  </div>
  <p v-if="reconnecting" class="notice">Connection to the server lost — reconnecting…</p>

  <div class="cards">
    <VideoCard
      v-for="card in r.visible.value"
      :key="card.key"
      :card="card"
      :current-format="r.format.value"
      :queue-position="card.status === 'queued' ? r.queuePosition(card) : 0"
      @download="r.download(card)"
      @unqueue="r.unqueue(card)"
      @save="r.save(card)"
      @pick="pick(card, $event)"
    />
  </div>

  <button v-if="r.historyLeft.value > 0" class="more-btn" @click="r.loadHistory">
    Show older ({{ r.historyLeft.value }})
  </button>

  <div v-if="r.showBar.value" class="dl-all">
    <SummaryBar
      :counts="r.counts.value"
      :loading="r.loading.value"
      :can-clear="r.canClear.value"
      @jump="r.jumpTo"
      @clear="r.clearFinished"
      @download-all="r.downloadAll"
    />
  </div>
</template>

<style scoped>
textarea {
  width: 100%;
  padding: 18px 20px;
  border: 1.5px solid var(--card-border);
  border-radius: var(--radius);
  background: var(--card);
  color: var(--fg);
  font-family: 'DM Mono', monospace;
  font-size: 0.88rem;
  outline: none;
  resize: none;
  min-height: 56px;
  transition: border-color 0.25s, box-shadow 0.25s;
  margin-bottom: 6px;
}
textarea:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(232, 93, 42, 0.08);
}
textarea::placeholder { color: var(--muted); }

.hint {
  font-size: 0.7rem;
  color: var(--muted);
  margin-bottom: 20px;
  letter-spacing: 0.02em;
}
.hint a { color: var(--accent); text-decoration: none; cursor: grab; }
.hint a:hover { color: var(--accent-hover); }

.controls {
  display: flex;
  gap: 10px;
  margin-bottom: 6px;
  align-items: center;
}
.pill-group {
  display: flex;
  border: 1.5px solid var(--card-border);
  border-radius: 10px;
  overflow: hidden;
  background: var(--card);
}
.pill {
  padding: 9px 18px;
  font-family: 'DM Mono', monospace;
  font-size: 0.76rem;
  border: none;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  transition: all 0.2s;
  letter-spacing: 0.03em;
  text-transform: uppercase;
}
.pill.active { background: var(--fg); color: var(--bg); }
.pill:not(.active):hover { color: var(--fg); }

.fetch-btn {
  flex: 1;
  padding: 10px 20px;
  border: none;
  border-radius: 10px;
  background: var(--accent);
  color: #fff;
  font-family: 'DM Mono', monospace;
  font-size: 0.82rem;
  font-weight: 500;
  cursor: pointer;
  transition: background 0.2s, transform 0.1s;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.fetch-btn:hover { background: var(--accent-hover); }
.fetch-btn:active { transform: scale(0.98); }
.fetch-btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }

.notice {
  font-size: 0.7rem;
  color: var(--warn);
  margin-top: 8px;
}

.cards { margin-top: 24px; }

.more-btn {
  display: block;
  width: 100%;
  margin-top: 4px;
  padding: 10px;
  border: 1.5px dashed var(--card-border);
  border-radius: 10px;
  background: transparent;
  color: var(--muted);
  font-family: 'DM Mono', monospace;
  font-size: 0.72rem;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  cursor: pointer;
}
.more-btn:hover { color: var(--fg); border-color: var(--muted); }

/* Summary + bulk actions, pinned to the bottom of the screen (the sticky box
   must be the one sitting in .page, not the bar inside it) */
.dl-all {
  position: sticky;
  bottom: 12px;
  z-index: 5;
}

@media (max-width: 500px) {
  .controls { flex-wrap: wrap; }
  .fetch-btn { width: 100%; }
}
</style>
