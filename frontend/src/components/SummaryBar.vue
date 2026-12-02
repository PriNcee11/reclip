<script setup lang="ts">
// Floating summary at the bottom: one badge per kind of card (click: jump to the
// first one), "Clear finished" and "Download all".
import { computed } from 'vue';
import Icon from './Icon.vue';
import type { Kind } from '../lib/useReclip';

const props = defineProps<{ counts: Record<Kind, number>; loading: boolean; canClear: boolean }>();
const emit = defineEmits<{ jump: [kind: Kind]; clear: []; downloadAll: [] }>();

const KIND_LABEL: Record<Kind, { text: string; badge: string }> = {
  todo: { text: 'to download', badge: 'badge-neutral' },
  active: { text: 'in progress', badge: 'badge-primary' },
  seen: { text: 'downloaded before', badge: 'badge-warning badge-soft' },
  failed: { text: 'failed', badge: 'badge-error badge-soft' },
  done: { text: 'done', badge: 'badge-success badge-soft' },
};

const stats = computed(() =>
  (Object.keys(KIND_LABEL) as Kind[])
    .filter(k => props.counts[k])
    .map(k => ({ kind: k, n: props.counts[k], ...KIND_LABEL[k] })),
);
const nothingLeft = computed(() => !props.counts.todo && !props.counts.seen && !props.counts.active && !props.loading);
</script>

<template>
  <div class="card card-border border-base-300 bg-base-100/90 mt-5 flex-row flex-wrap items-center gap-2 p-2.5 shadow-[0_10px_30px_rgba(58,58,56,0.14)] backdrop-blur-md">
    <div class="flex flex-[1_1_220px] flex-wrap items-center gap-1.5 pl-1">
      <span v-if="nothingLeft" class="text-success flex items-center gap-1 text-xs">
        <Icon name="check" class="size-4" /> All done
      </span>
      <button
        v-for="s in stats"
        :key="s.kind"
        class="badge cursor-pointer gap-1 font-mono text-[0.68rem] transition-transform hover:scale-105"
        :class="s.badge"
        @click="emit('jump', s.kind)"
      >
        <b>{{ s.n }}</b> {{ s.text }}
      </button>
      <button v-if="canClear" class="btn btn-ghost btn-xs text-muted font-normal" @click="emit('clear')">Clear finished</button>
    </div>
    <button v-if="counts.todo" class="btn btn-primary flex-auto font-medium sm:flex-none" @click="emit('downloadAll')">
      <Icon name="download" class="size-4.5" /> Download all ({{ counts.todo }})
    </button>
  </div>
</template>
