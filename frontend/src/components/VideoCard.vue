<script setup lang="ts">
// A link pasted in this session (or a download started elsewhere).
import { computed } from 'vue';
import CardActions from './CardActions.vue';
import Icon from './Icon.vue';
import type { Card, MediaFormat } from '../lib/useReclip';
import { fmtDur, fmtWhen, friendlyError } from '../lib/format';

const props = defineProps<{ card: Card; currentFormat: MediaFormat; queuePosition: number }>();
const emit = defineEmits<{ download: []; unqueue: []; save: []; pick: [formatId: string] }>();

const c = computed(() => props.card);
const seen = computed(() => c.value.status === 'ready' && !!c.value.downloaded);
// Queued and finished cards keep the format they were queued with
const isAudio = computed(() => (c.value.format || props.currentFormat) === 'audio');
const done = computed(() => c.value.status === 'done');
</script>

<template>
  <!-- Fetching the link -->
  <div v-if="c.status === 'loading'" :id="`card-${c.key}`" class="card card-border border-base-300 bg-base-100 animate-slide-up sm:card-side overflow-hidden">
    <div class="skeleton h-44 w-full shrink-0 rounded-none sm:h-auto sm:min-h-24 sm:w-44" />
    <div class="card-body gap-2 p-4">
      <div class="skeleton h-4 w-3/4" />
      <div class="skeleton h-3 w-1/3" />
      <div class="skeleton mt-1 h-8 w-28" />
    </div>
  </div>

  <!-- Could not read the link -->
  <div v-else-if="c.status === 'info-error'" :id="`card-${c.key}`" role="alert" class="alert alert-error alert-soft animate-slide-up items-start">
    <Icon name="alert" class="mt-0.5 size-5 shrink-0" />
    <div class="min-w-0">
      <h3 class="font-serif text-base leading-tight">Could not fetch this link</h3>
      <p class="text-[0.72rem]">{{ friendlyError(c.error || '') }}</p>
      <p class="mt-1 truncate text-[0.65rem] opacity-60">{{ c.url }}</p>
    </div>
  </div>

  <!-- Ready, queued, downloading, done or failed -->
  <div
    v-else
    :id="`card-${c.key}`"
    class="card card-border bg-base-100 animate-slide-up sm:card-side overflow-hidden transition-[border-color,opacity]"
    :class="[
      seen ? 'border-warning/40' : c.status === 'downloading' ? 'border-primary/40' : 'border-base-300',
      done ? 'opacity-70 hover:opacity-100' : '',
    ]"
  >
    <!-- daisyUI sizes the figure's direct child to fill it: one wrapper, badges inside -->
    <figure class="bg-base-300 text-muted shrink-0 sm:h-auto sm:min-h-24 sm:w-44" :class="isAudio ? 'h-24' : 'h-44'">
      <div class="relative flex size-full items-center justify-center">
        <div v-if="isAudio" class="from-primary/15 to-base-300 text-primary flex size-full items-center justify-center bg-gradient-to-br">
          <Icon name="music" class="size-10" />
        </div>
        <img v-else-if="c.thumbnail" :src="c.thumbnail" alt="" loading="lazy" class="size-full object-cover">
        <Icon v-else name="image" class="size-9 opacity-50" />
        <span v-if="c.duration" class="badge badge-sm bg-base-content/75 text-base-100 absolute right-2 bottom-2 border-0 font-mono">
          {{ fmtDur(c.duration) }}
        </span>
        <span v-if="c.source === 'extension'" class="badge badge-sm badge-neutral absolute top-2 left-2">Extension</span>
      </div>
    </figure>

    <div class="card-body min-w-0 gap-1.5 p-4">
      <h2 class="font-serif text-[1.05rem] leading-snug sm:truncate">{{ c.title || 'Untitled' }}</h2>
      <div class="flex flex-wrap items-center gap-1.5">
        <span v-if="c.uploader" class="text-muted text-[0.68rem] tracking-wide uppercase">{{ c.uploader }}</span>
        <span class="badge badge-ghost badge-xs font-mono">{{ isAudio ? 'MP3' : 'MP4' }}</span>
        <span v-if="seen" class="badge badge-soft badge-warning badge-sm">
          Downloaded {{ fmtWhen(c.downloaded?.at) }} as {{ c.downloaded?.format === 'audio' ? 'MP3' : 'MP4' }}
        </span>
      </div>
      <CardActions
        class="mt-1.5"
        :card="c"
        :audio="isAudio"
        :queue-position="queuePosition"
        @download="emit('download')"
        @unqueue="emit('unqueue')"
        @save="emit('save')"
        @pick="emit('pick', $event)"
      />
    </div>
  </div>
</template>
