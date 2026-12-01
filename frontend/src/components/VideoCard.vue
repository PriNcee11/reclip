<script setup lang="ts">
import { computed } from 'vue';
import type { Card, MediaFormat } from '../lib/useReclip';
import { fmtDur, fmtWhen, friendlyError, progressText } from '../lib/format';

const props = defineProps<{
  card: Card;
  currentFormat: MediaFormat;
  queuePosition: number;
}>();

const emit = defineEmits<{
  download: [];
  unqueue: [];
  save: [];
  pick: [formatId: string];
}>();

const c = computed(() => props.card);
const seen = computed(() => c.value.status === 'ready' && !!c.value.downloaded);
const past = computed(() => c.value.status === 'history');
// Queued and finished cards keep the format they were queued with
const isAudio = computed(() => !past.value && (c.value.format || props.currentFormat) === 'audio');
const showChips = computed(() => !isAudio.value && (c.value.formats?.length ?? 0) > 1);
const downloadedAs = computed(() => (c.value.downloaded?.format === 'audio' ? 'MP3' : 'MP4'));
</script>

<template>
  <!-- Loading skeleton -->
  <div v-if="c.status === 'loading'" :id="`card-${c.key}`" class="card">
    <div class="card-thumb loading" />
    <div class="card-body">
      <div class="skeleton-line medium" />
      <div class="skeleton-line short" />
    </div>
  </div>

  <!-- Could not read the link -->
  <div v-else-if="c.status === 'info-error'" :id="`card-${c.key}`" class="card card-error">
    <div class="card-thumb">
      <div class="card-error-icon">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10" /><line x1="15" y1="9" x2="9" y2="15" /><line x1="9" y1="9" x2="15" y2="15" /></svg>
      </div>
    </div>
    <div class="card-body">
      <div class="card-title error-title">Could not fetch video</div>
      <div class="card-error-msg">{{ friendlyError(c.error || '') }}</div>
      <div class="card-error-url">{{ c.url }}</div>
    </div>
  </div>

  <!-- Ready, queued, downloading, done, failed, or a past download -->
  <div
    v-else
    :id="`card-${c.key}`"
    class="card"
    :class="{ seen, 'is-done': c.status === 'done', history: past, compact: c.compact }"
  >
    <div class="card-thumb">
      <div v-if="isAudio" class="no-thumb audio">
        <svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><polygon points="5 3 19 12 5 21 5 3" /></svg>
      </div>
      <img v-else-if="c.thumbnail" :src="c.thumbnail" alt="" loading="lazy">
      <div v-else class="no-thumb">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="20" rx="2" /><circle cx="8" cy="8" r="1.5" /><path d="m21 15-5-5L5 21" /></svg>
      </div>
    </div>

    <div class="card-body">
      <div class="card-title">{{ c.title || 'Untitled' }}</div>
      <div class="card-meta">{{ c.uploader }}{{ c.duration ? ' · ' + fmtDur(c.duration) : '' }}</div>
      <div v-if="seen" class="card-seen">Already downloaded {{ fmtWhen(c.downloaded?.at) }} as {{ downloadedAs }}</div>

      <div class="card-actions">
        <template v-if="past">
          <button class="card-dl-btn" @click="emit('download')">Download again</button>
          <span class="card-status">Downloaded {{ fmtWhen(c.downloaded?.at) }} as {{ downloadedAs }}</span>
        </template>
        <template v-else-if="c.status === 'ready'">
          <button class="card-dl-btn" @click="emit('download')">{{ seen ? 'Download again' : 'Download' }}</button>
          <template v-if="showChips">
            <button
              v-for="f in c.formats"
              :key="f.id"
              class="q-chip"
              :class="{ active: f.id === c.selectedFormatId }"
              @click="emit('pick', f.id)"
            >{{ f.label }}</button>
          </template>
        </template>
        <template v-else-if="c.status === 'queued'">
          <button class="card-dl-btn" @click="emit('unqueue')">Remove</button>
          <span class="card-status">Queued #{{ queuePosition }}</span>
        </template>
        <span v-else-if="c.status === 'downloading'" class="card-status downloading">
          <span class="spin" /> {{ progressText(c.progress) || 'Downloading...' }}
        </span>
        <template v-else-if="c.status === 'done'">
          <button class="card-dl-btn done" @click="emit('save')">Save</button>
          <span class="card-status done">{{ c.filename || '' }}</span>
        </template>
        <template v-else-if="c.status === 'error'">
          <button class="card-dl-btn" @click="emit('download')">Retry</button>
          <span class="card-status error">{{ friendlyError(c.error || 'Download failed') }}</span>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.card {
  display: flex;
  gap: 14px;
  border: 1.5px solid var(--card-border);
  border-radius: var(--radius);
  background: var(--card);
  padding: 14px;
  margin-bottom: 10px;
  animation: slideUp 0.4s cubic-bezier(0.16, 1, 0.3, 1);
}
@keyframes slideUp {
  from { opacity: 0; transform: translateY(12px); }
  to { opacity: 1; transform: translateY(0); }
}

.card-thumb {
  width: 120px;
  min-width: 120px;
  height: 80px;
  border-radius: 8px;
  overflow: hidden;
  background: var(--card-border);
  flex-shrink: 0;
  position: relative;
}
.card-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.no-thumb {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--muted);
}
.no-thumb.audio { color: var(--accent); }
.no-thumb svg {
  width: 28px;
  height: 28px;
  opacity: 0.5;
}

/* Shimmer skeleton while loading */
.card-thumb.loading {
  background: var(--shimmer);
  background-size: 200% 100%;
  animation: shimmer 1.5s infinite;
}
.skeleton-line {
  height: 12px;
  border-radius: 4px;
  background: var(--shimmer);
  background-size: 200% 100%;
  animation: shimmer 1.5s infinite;
  margin-bottom: 6px;
}
.skeleton-line.short { width: 40%; height: 10px; }
.skeleton-line.medium { width: 75%; }
@keyframes shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.card-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.card-title {
  font-family: 'Instrument Serif', serif;
  font-size: 1rem;
  line-height: 1.3;
  color: var(--fg);
  margin-bottom: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-title.error-title { color: var(--error); }
.card-meta {
  font-size: 0.68rem;
  color: var(--muted);
  letter-spacing: 0.03em;
  text-transform: uppercase;
  margin-bottom: 8px;
}

.card-actions {
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
}

.card-dl-btn {
  padding: 6px 14px;
  border: none;
  border-radius: 7px;
  background: var(--fg);
  color: var(--bg);
  font-family: 'DM Mono', monospace;
  font-size: 0.7rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  letter-spacing: 0.03em;
  text-transform: uppercase;
}
.card-dl-btn:hover { background: #2d2d2a; }
.card-dl-btn:disabled { opacity: 0.4; cursor: not-allowed; }
.card-dl-btn.done { background: var(--success); color: #fff; }

.card-status {
  font-size: 0.68rem;
  color: var(--muted);
}
.card-status.downloading { color: var(--accent); }
.card-status.done { color: var(--success); }
.card-status.error { color: var(--error); }

.q-chip {
  padding: 4px 10px;
  border: 1.5px solid var(--card-border);
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-family: 'DM Mono', monospace;
  font-size: 0.65rem;
  cursor: pointer;
  transition: all 0.2s;
}
.q-chip.active {
  border-color: var(--fg);
  color: var(--fg);
  background: rgba(26, 26, 24, 0.04);
}
.q-chip:hover:not(.active) { border-color: var(--muted); }

/* Error card */
.card.card-error {
  border-color: rgba(196, 61, 61, 0.2);
  background: rgba(196, 61, 61, 0.03);
}
.card-error-icon {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(196, 61, 61, 0.08);
  color: var(--error);
}
.card-error-icon svg { width: 24px; height: 24px; }
.card-error-msg {
  font-size: 0.72rem;
  color: var(--error);
  margin-top: 2px;
  line-height: 1.4;
}
.card-error-url {
  font-size: 0.65rem;
  color: var(--muted);
  word-break: break-all;
  margin-top: 4px;
}

/* Finished cards step back so the pending ones stand out */
.card.is-done { opacity: 0.55; transition: opacity 0.2s; }
.card.is-done:hover { opacity: 1; }

/* Link downloaded before (any earlier session) */
.card.seen { border-color: rgba(165, 97, 10, 0.35); }
.card-seen {
  font-size: 0.68rem;
  color: var(--warn);
  line-height: 1.4;
  margin-bottom: 8px;
}

/* Past downloads (the server's history), below this session's cards */
.card.history { opacity: 0.75; transition: opacity 0.2s; }
.card.history:hover { opacity: 1; }
/* ...and stay compact while being downloaded again */
.card.compact { padding: 10px 14px; }
.card.compact .card-thumb { width: 84px; min-width: 84px; height: 54px; }
.card.compact .card-meta { margin-bottom: 4px; }

/* Blink when a pasted link already has a card, or a counter is clicked */
.card.flash { animation: flash 1.4s ease-out; }
@keyframes flash {
  0%, 100% { box-shadow: 0 0 0 0 transparent; }
  25% { box-shadow: 0 0 0 3px var(--accent); }
}

@media (max-width: 500px) {
  .card { flex-direction: column; gap: 10px; }
  .card-thumb {
    width: 100%;
    min-width: unset;
    height: 160px;
  }
  .card-title { white-space: normal; }
  /* History cards stay compact rows on the phone too */
  .card.compact { flex-direction: row; gap: 12px; }
  .card.compact .card-thumb { width: 72px; min-width: 72px; height: 48px; }
  .card.compact .card-title { white-space: nowrap; }
}
</style>
