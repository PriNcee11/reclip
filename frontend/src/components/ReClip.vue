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
  <textarea
    v-model="text"
    class="textarea mb-1.5 min-h-14 w-full resize-none px-5 py-4 text-[0.88rem] focus:border-primary focus:outline-3 focus:outline-primary/10"
    placeholder="Paste one or more URLs..."
    rows="2"
    @keydown="onKey"
  />
  <p class="text-muted mb-5 text-[0.7rem] tracking-wide">
    Multiple links? Separate with spaces, commas, or newlines.<br>
    Drag <a :href="bookmarklet" class="link link-primary cursor-grab no-underline" title="Drag me to the bookmarks bar" @click.prevent>Send to ReClip</a>
    to your bookmarks bar: on any page, it sends the video players there to ReClip and downloads them.
  </p>

  <div class="mb-1.5 flex flex-wrap items-center gap-2.5 sm:flex-nowrap">
    <div class="join rounded-field border-base-300 bg-base-100 border-[1.5px]">
      <button
        v-for="f in formats"
        :key="f.id"
        class="btn join-item border-0 font-medium px-[18px] text-[0.76rem] tracking-wide uppercase"
        :class="r.format.value === f.id ? 'btn-neutral' : 'btn-ghost text-muted hover:text-base-content'"
        @click="r.format.value = f.id"
      >{{ f.label }}</button>
    </div>
    <button class="btn btn-primary w-full flex-1 font-medium text-[0.82rem] tracking-wider uppercase sm:w-auto" :disabled="r.fetching.value" @click="submit">
      {{ r.fetching.value ? 'Loading...' : 'Fetch' }}
    </button>
  </div>
  <p v-if="reconnecting" class="text-warning mt-2 text-[0.7rem]">Connection to the server lost — reconnecting…</p>

  <div class="mt-6">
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

  <button
    v-if="r.historyLeft.value > 0"
    class="btn btn-ghost btn-block border-base-300 text-muted hover:border-muted hover:text-base-content mt-1 border-[1.5px] border-dashed text-[0.72rem] tracking-wider uppercase"
    @click="r.loadHistory"
  >
    Show older ({{ r.historyLeft.value }})
  </button>

  <!-- Pinned to the bottom of the screen: the sticky box must sit in the page column -->
  <div v-if="r.showBar.value" class="sticky bottom-3 z-5">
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
