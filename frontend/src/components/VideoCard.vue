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

// Layout: a column with a big thumbnail on the phone, a row from 640px up.
// Compact cards (past downloads) are a small row everywhere.
const shell = 'card border-base-300 bg-base-100 animate-slide-up mb-2.5 gap-3.5 border-[1.5px]';
const frame = computed(() => (c.value.compact ? 'card-side items-center gap-3 px-3.5 py-2.5' : 'sm:card-side p-3.5'));
const thumb = computed(() =>
  c.value.compact
    ? 'h-12 w-[72px] min-w-[72px] sm:h-[54px] sm:w-[84px] sm:min-w-[84px]'
    : 'h-40 w-full sm:h-20 sm:w-[120px] sm:min-w-[120px]',
);
const title = computed(() => (c.value.compact ? 'truncate' : 'sm:truncate'));
</script>

<template>
  <!-- Loading skeleton -->
  <div v-if="c.status === 'loading'" :id="`card-${c.key}`" :class="[shell, 'sm:card-side p-3.5']">
    <div class="skeleton h-40 w-full shrink-0 rounded-lg sm:h-20 sm:w-[120px]" />
    <div class="flex flex-1 flex-col justify-center gap-1.5">
      <div class="skeleton h-3 w-3/4" />
      <div class="skeleton h-2.5 w-2/5" />
    </div>
  </div>

  <!-- Could not read the link -->
  <div v-else-if="c.status === 'info-error'" :id="`card-${c.key}`" :class="[shell, 'sm:card-side border-error/20 bg-error/[0.03] p-3.5']">
    <div class="bg-error/10 text-error flex h-40 w-full shrink-0 items-center justify-center rounded-lg sm:h-20 sm:w-[120px]">
      <svg class="size-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10" /><line x1="15" y1="9" x2="9" y2="15" /><line x1="9" y1="9" x2="15" y2="15" /></svg>
    </div>
    <div class="flex min-w-0 flex-1 flex-col justify-center">
      <div class="text-error font-serif text-base leading-tight">Could not fetch video</div>
      <div class="text-error mt-0.5 text-[0.72rem] leading-snug">{{ friendlyError(c.error || '') }}</div>
      <div class="text-muted mt-1 text-[0.65rem] break-all">{{ c.url }}</div>
    </div>
  </div>

  <!-- Ready, queued, downloading, done, failed, or a past download -->
  <div
    v-else
    :id="`card-${c.key}`"
    :class="[
      shell,
      frame,
      {
        'border-warning/35': seen,
        'opacity-55 transition-opacity hover:opacity-100': c.status === 'done',
        'opacity-75 transition-opacity hover:opacity-100': past,
      },
    ]"
  >
    <div :class="[thumb, 'bg-base-300 text-muted relative flex shrink-0 items-center justify-center overflow-hidden rounded-lg']">
      <svg v-if="isAudio" class="text-primary size-7 opacity-50" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3" /></svg>
      <img v-else-if="c.thumbnail" :src="c.thumbnail" alt="" loading="lazy" class="size-full object-cover">
      <svg v-else class="size-7 opacity-50" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="20" rx="2" /><circle cx="8" cy="8" r="1.5" /><path d="m21 15-5-5L5 21" /></svg>
    </div>

    <div class="flex min-w-0 flex-1 flex-col justify-center">
      <div :class="[title, 'mb-0.5 font-serif text-base leading-tight']">{{ c.title || 'Untitled' }}</div>
      <div :class="[c.compact ? 'mb-1' : 'mb-2', 'text-muted text-[0.68rem] tracking-wide uppercase']">
        {{ c.uploader }}{{ c.duration ? ' · ' + fmtDur(c.duration) : '' }}
      </div>
      <div v-if="seen" class="text-warning mb-2 text-[0.68rem] leading-snug">
        Already downloaded {{ fmtWhen(c.downloaded?.at) }} as {{ downloadedAs }}
      </div>

      <div class="flex flex-wrap items-center gap-1.5 text-[0.68rem]">
        <template v-if="past">
          <button class="btn btn-neutral btn-xs font-medium uppercase" @click="emit('download')">Download again</button>
          <span class="text-muted">Downloaded {{ fmtWhen(c.downloaded?.at) }} as {{ downloadedAs }}</span>
        </template>
        <template v-else-if="c.status === 'ready'">
          <button class="btn btn-neutral btn-xs font-medium uppercase" @click="emit('download')">{{ seen ? 'Download again' : 'Download' }}</button>
          <template v-if="showChips">
            <button
              v-for="f in c.formats"
              :key="f.id"
              class="btn btn-xs btn-ghost border-[1.5px]"
              :class="f.id === c.selectedFormatId ? 'border-neutral text-base-content' : 'border-base-300 text-muted'"
              @click="emit('pick', f.id)"
            >{{ f.label }}</button>
          </template>
        </template>
        <template v-else-if="c.status === 'queued'">
          <button class="btn btn-neutral btn-xs font-medium uppercase" @click="emit('unqueue')">Remove</button>
          <span class="text-muted">Queued #{{ queuePosition }}</span>
        </template>
        <span v-else-if="c.status === 'downloading'" class="text-primary flex items-center gap-1.5">
          <span class="loading loading-spinner loading-xs" /> {{ progressText(c.progress) || 'Downloading...' }}
        </span>
        <template v-else-if="c.status === 'done'">
          <button class="btn btn-success btn-xs font-medium uppercase" @click="emit('save')">Save</button>
          <span class="text-success">{{ c.filename || '' }}</span>
        </template>
        <template v-else-if="c.status === 'error'">
          <button class="btn btn-neutral btn-xs font-medium uppercase" @click="emit('download')">Retry</button>
          <span class="text-error">{{ friendlyError(c.error || 'Download failed') }}</span>
        </template>
      </div>
    </div>
  </div>
</template>
