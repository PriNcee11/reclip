<script setup lang="ts">
// What you can do with a card in each state. `compact` is the history row:
// icon buttons with tooltips and a round progress instead of a bar.
import { computed } from 'vue';
import Icon from './Icon.vue';
import type { Card } from '../lib/useReclip';
import { friendlyError, progressText } from '../lib/format';

const props = defineProps<{ card: Card; queuePosition: number; compact?: boolean; audio?: boolean }>();
const emit = defineEmits<{ download: []; unqueue: []; save: []; pick: [formatId: string] }>();

const c = computed(() => props.card);
const percent = computed(() => c.value.progress?.percent ?? null);
const progress = computed(() => progressText(c.value.progress) || 'Starting…');
const showQualities = computed(() => !props.audio && (c.value.formats?.length ?? 0) > 1);
</script>

<template>
  <!-- History row -->
  <div v-if="compact" class="flex items-center gap-1">
    <div v-if="c.status === 'downloading'" class="tooltip tooltip-left" :data-tip="progress">
      <div
        v-if="percent != null"
        class="radial-progress text-primary text-[0.55rem]"
        :style="{ '--value': Math.floor(percent), '--size': '2.1rem', '--thickness': '3px' }"
        role="progressbar"
      >{{ Math.floor(percent) }}%</div>
      <span v-else class="loading loading-spinner loading-sm text-primary" />
    </div>
    <template v-else-if="c.status === 'queued'">
      <span class="badge badge-ghost badge-sm">#{{ queuePosition }}</span>
      <button class="btn btn-ghost btn-sm btn-square" aria-label="Remove from queue" @click="emit('unqueue')">
        <Icon name="close" class="size-4" />
      </button>
    </template>
    <button v-else-if="c.status === 'done'" class="btn btn-success btn-sm font-medium" @click="emit('save')">Save</button>
    <div v-else-if="c.status === 'error'" class="tooltip tooltip-left tooltip-error" :data-tip="friendlyError(c.error || 'Download failed')">
      <button class="btn btn-ghost btn-sm btn-square text-error" aria-label="Retry" @click="emit('download')">
        <Icon name="retry" class="size-4" />
      </button>
    </div>
    <div v-else class="tooltip tooltip-left" data-tip="Download again">
      <button class="btn btn-ghost btn-sm btn-square" aria-label="Download again" @click="emit('download')">
        <Icon name="download" class="size-4.5" />
      </button>
    </div>
  </div>

  <!-- Card -->
  <div v-else class="flex flex-wrap items-center gap-2">
    <template v-if="c.status === 'ready'">
      <button class="btn btn-sm font-medium" :class="c.downloaded ? 'btn-outline' : 'btn-neutral'" @click="emit('download')">
        <Icon name="download" class="size-4" />
        {{ c.downloaded ? 'Download again' : 'Download' }}
      </button>
      <select
        v-if="showQualities"
        class="select select-sm w-auto min-w-24 font-mono text-xs"
        aria-label="Quality"
        :value="c.selectedFormatId ?? undefined"
        @change="emit('pick', ($event.target as HTMLSelectElement).value)"
      >
        <option v-for="f in c.formats" :key="f.id" :value="f.id">{{ f.label }}</option>
      </select>
    </template>

    <template v-else-if="c.status === 'queued'">
      <span class="badge badge-soft badge-neutral">Queued #{{ queuePosition }}</span>
      <button class="btn btn-ghost btn-sm" @click="emit('unqueue')">Remove</button>
    </template>

    <div v-else-if="c.status === 'downloading'" class="w-full">
      <progress
        class="progress progress-primary h-1.5 w-full"
        :value="percent ?? undefined"
        max="100"
      />
      <div class="text-primary mt-1 flex items-center gap-1.5 text-[0.7rem]">
        <span class="loading loading-spinner loading-xs" /> {{ progress }}
      </div>
    </div>

    <template v-else-if="c.status === 'done'">
      <button class="btn btn-success btn-sm font-medium" @click="emit('save')">
        <Icon name="check" class="size-4" /> Save
      </button>
      <span class="text-muted min-w-0 truncate text-[0.7rem]">{{ c.filename }}</span>
    </template>

    <template v-else-if="c.status === 'error'">
      <button class="btn btn-sm btn-outline btn-error font-medium" @click="emit('download')">
        <Icon name="retry" class="size-4" /> Retry
      </button>
      <span class="text-error text-[0.7rem]">{{ friendlyError(c.error || 'Download failed') }}</span>
    </template>
  </div>
</template>
