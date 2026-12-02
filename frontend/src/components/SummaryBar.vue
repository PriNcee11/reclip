<script setup lang="ts">
import { computed } from 'vue';
import type { Kind } from '../lib/useReclip';

const props = defineProps<{
  counts: Record<Kind, number>;
  loading: boolean;
  canClear: boolean;
}>();

const emit = defineEmits<{
  jump: [kind: Kind];
  clear: [];
  downloadAll: [];
}>();

const stats = computed(() => {
  const n = props.counts;
  const out: { kind: Kind; text: string }[] = [];
  if (n.todo) out.push({ kind: 'todo', text: `${n.todo} to download` });
  if (n.seen) out.push({ kind: 'seen', text: `${n.seen} already downloaded` });
  if (n.active) out.push({ kind: 'active', text: `${n.active} in progress` });
  if (n.failed) out.push({ kind: 'failed', text: `${n.failed} failed` });
  if (n.done) out.push({ kind: 'done', text: `${n.done} done` });
  return out;
});

const color: Record<Kind, string> = {
  todo: 'text-base-content font-medium',
  seen: 'text-warning',
  active: 'text-primary',
  failed: 'text-error',
  done: '',
};
const stat = 'cursor-pointer uppercase underline decoration-dotted underline-offset-3 hover:text-base-content';

const nothingLeft = computed(() => !props.counts.todo && !props.counts.seen && !props.counts.active && !props.loading);
</script>

<template>
  <div class="card border-base-300 bg-base-200/95 mt-4 flex-row flex-wrap items-center gap-x-2.5 gap-y-2 border-[1.5px] p-2.5 shadow-[0_8px_28px_rgba(58,58,56,0.12)] backdrop-blur-sm">
    <div class="text-muted flex-[1_1_220px] pl-1 text-[0.68rem] leading-[1.7] tracking-wide uppercase">
      <span v-if="nothingLeft" class="text-success">Nothing left to download</span>
      <template v-for="(s, i) in stats" :key="s.kind">
        <span v-if="i > 0 || nothingLeft" class="mx-1.5 opacity-60">·</span>
        <button :class="[stat, color[s.kind]]" @click="emit('jump', s.kind)">{{ s.text }}</button>
      </template>
      <template v-if="canClear">
        <span v-if="stats.length || nothingLeft" class="mx-1.5 opacity-60">·</span>
        <button class="hover:text-base-content cursor-pointer uppercase underline" @click="emit('clear')">Clear finished</button>
      </template>
    </div>
    <button v-if="counts.todo" class="btn btn-neutral flex-auto font-medium text-[0.82rem] tracking-wider uppercase sm:flex-none" @click="emit('downloadAll')">
      Download all ({{ counts.todo }})
    </button>
  </div>
</template>
