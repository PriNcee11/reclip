<script setup lang="ts">
// The interactive part of the page (Astro "island"): everything below the title.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import HistoryRow from './HistoryRow.vue';
import Icon from './Icon.vue';
import SummaryBar from './SummaryBar.vue';
import VideoCard from './VideoCard.vue';
import { useReclip, type Card, type MediaFormat } from '../lib/useReclip';

const r = useReclip();
const text = ref('');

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

// The live job stream (SSE): green while connected; EventSource reconnects alone
const status = computed(() => (r.live.value
  ? { dot: 'status-success', text: 'Live' }
  : { dot: 'status-warning animate-pulse', text: 'Reconnecting' }));

onMounted(r.startPage);
onBeforeUnmount(r.stopPage);
</script>

<template>
  <!-- Paste box: the links, the format and Fetch, in one panel -->
  <div class="card card-border border-base-300 bg-base-100 focus-within:border-primary focus-within:ring-primary/10 shadow-sm transition focus-within:ring-4">
    <div class="card-body gap-2 p-3">
      <textarea
        v-model="text"
        class="textarea textarea-ghost min-h-16 w-full resize-none border-0 bg-transparent px-2 text-[0.9rem] focus:outline-none"
        placeholder="Paste links…"
        rows="2"
        aria-label="Links to download"
        @keydown="onKey"
      />
      <div class="flex items-center gap-2">
        <div class="join" role="radiogroup" aria-label="Format">
          <input
            v-for="f in formats"
            :key="f.id"
            v-model="r.format.value"
            type="radio"
            name="format"
            :value="f.id"
            :aria-label="f.label"
            class="join-item btn btn-sm checked:btn-neutral font-medium"
          >
        </div>
        <div class="text-muted hidden items-center gap-1.5 text-[0.65rem] tracking-wide uppercase sm:flex" :title="r.live.value ? 'Progress arrives live' : 'Connection lost: reconnecting'">
          <span class="status" :class="status.dot" /> {{ status.text }}
        </div>
        <button class="btn btn-primary btn-sm ml-auto px-5 font-medium" :disabled="r.fetching.value" @click="submit">
          <span v-if="r.fetching.value" class="loading loading-spinner loading-xs" />
          {{ r.fetching.value ? 'Fetching' : 'Fetch' }}
          <kbd v-if="!r.fetching.value" class="kbd kbd-xs text-base-content/70 hidden sm:inline-flex">↵</kbd>
        </button>
      </div>
    </div>
  </div>

  <!-- This session's links -->
  <div v-if="r.topCards.value.length" class="mt-6 flex flex-col gap-3">
    <VideoCard
      v-for="card in r.topCards.value"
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

  <!-- Past downloads -->
  <template v-if="r.pastCards.value.length">
    <div class="divider text-muted mt-8 text-[0.65rem] tracking-widest uppercase">History</div>
    <ul class="list card-border border-base-300 bg-base-100 rounded-box">
      <HistoryRow
        v-for="card in r.pastCards.value"
        :key="card.key"
        :card="card"
        :queue-position="card.status === 'queued' ? r.queuePosition(card) : 0"
        @download="r.download(card)"
        @unqueue="r.unqueue(card)"
        @save="r.save(card)"
      />
    </ul>
    <button v-if="r.historyLeft.value > 0" class="btn btn-ghost btn-sm btn-block text-muted mt-2 font-normal" @click="r.loadHistory">
      Show older ({{ r.historyLeft.value }})
    </button>
  </template>

  <!-- Pinned to the bottom of the screen: the sticky box must sit in the page column -->
  <div v-if="r.showBar.value" class="sticky bottom-3 z-10">
    <SummaryBar
      :counts="r.counts.value"
      :loading="r.loading.value"
      :can-clear="r.canClear.value"
      @jump="r.jumpTo"
      @clear="r.clearFinished"
      @download-all="r.downloadAll"
    />
  </div>

  <!-- Toasts: saved files and failed downloads -->
  <div class="toast toast-top toast-end z-20">
    <TransitionGroup name="toast">
      <div v-for="n in r.notices" :key="n.id" role="status" class="alert alert-soft py-2 text-xs shadow-md" :class="n.kind === 'success' ? 'alert-success' : 'alert-error'">
        <Icon :name="n.kind === 'success' ? 'check' : 'alert'" class="size-4" />
        <span class="max-w-64 truncate">{{ n.text }}</span>
      </div>
    </TransitionGroup>
  </div>
</template>

<style>
.toast-enter-active,
.toast-leave-active { transition: all 0.25s ease; }
.toast-enter-from,
.toast-leave-to { opacity: 0; transform: translateX(16px); }
</style>
