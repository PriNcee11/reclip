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

const nothingLeft = computed(() => !props.counts.todo && !props.counts.seen && !props.counts.active && !props.loading);
</script>

<template>
  <div class="dl-all-bar">
    <div class="bar-summary">
      <span v-if="nothingLeft" class="bar-stat all-done">Nothing left to download</span>
      <template v-for="(s, i) in stats" :key="s.kind">
        <span v-if="i > 0 || nothingLeft" class="bar-sep">·</span>
        <button class="bar-stat" :class="s.kind" @click="emit('jump', s.kind)">{{ s.text }}</button>
      </template>
      <template v-if="canClear">
        <span v-if="stats.length || nothingLeft" class="bar-sep">·</span>
        <button class="bar-stat clear" @click="emit('clear')">Clear finished</button>
      </template>
    </div>
    <button v-if="counts.todo" class="dl-all-btn" @click="emit('downloadAll')">Download all ({{ counts.todo }})</button>
  </div>
</template>

<style scoped>
.dl-all-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
  margin-top: 16px;
  padding: 10px;
  border: 1.5px solid var(--card-border);
  border-radius: var(--radius);
  background: rgba(244, 241, 235, 0.94);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  box-shadow: 0 8px 28px rgba(58, 58, 56, 0.12);
}
.bar-summary {
  flex: 1 1 220px;
  font-size: 0.68rem;
  color: var(--muted);
  letter-spacing: 0.03em;
  text-transform: uppercase;
  line-height: 1.7;
  padding-left: 4px;
}
.bar-stat {
  border: none;
  background: none;
  padding: 0;
  font: inherit;
  letter-spacing: inherit;
  text-transform: inherit;
  color: inherit;
  cursor: pointer;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}
.bar-stat:hover { color: var(--fg); }
.bar-stat.todo { color: var(--fg); font-weight: 500; }
.bar-stat.active { color: var(--accent); }
.bar-stat.seen { color: var(--warn); }
.bar-stat.failed { color: var(--error); }
.bar-stat.clear { text-decoration: underline; }
.bar-stat.all-done { color: var(--success); text-decoration: none; cursor: default; }
.bar-sep { margin: 0 6px; opacity: 0.6; }
.dl-all-btn {
  flex: 0 0 auto;
  padding: 11px 16px;
  border: none;
  border-radius: 10px;
  background: var(--fg);
  color: var(--bg);
  font-family: 'DM Mono', monospace;
  font-size: 0.82rem;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.dl-all-btn:hover { background: #2d2d2a; }

@media (max-width: 500px) {
  .dl-all-btn { flex: 1 1 auto; }
}
</style>
