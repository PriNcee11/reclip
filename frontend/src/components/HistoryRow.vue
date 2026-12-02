<script setup lang="ts">
// One past download from the server's history, as a row of daisyUI's list.
import { computed } from 'vue';
import CardActions from './CardActions.vue';
import Icon from './Icon.vue';
import type { Card } from '../lib/useReclip';
import { fmtDur, fmtWhen } from '../lib/format';

const props = defineProps<{ card: Card; queuePosition: number }>();
const emit = defineEmits<{ download: []; unqueue: []; save: [] }>();

const c = computed(() => props.card);
const wasAudio = computed(() => c.value.downloaded?.format === 'audio');
</script>

<template>
  <li :id="`card-${c.key}`" class="list-row items-center gap-3 px-3 py-2.5">
    <div class="bg-base-300 text-muted flex h-10 w-16 items-center justify-center overflow-hidden rounded-md">
      <img v-if="c.thumbnail" :src="c.thumbnail" alt="" loading="lazy" class="size-full object-cover">
      <Icon v-else :name="wasAudio ? 'music' : 'image'" class="size-5 opacity-60" />
    </div>
    <div class="min-w-0">
      <div class="truncate font-serif text-[0.95rem] leading-tight">{{ c.title || 'Untitled' }}</div>
      <div class="text-muted truncate text-[0.65rem] tracking-wide uppercase">
        {{ fmtWhen(c.downloaded?.at) }} · {{ wasAudio ? 'MP3' : 'MP4' }}<template v-if="c.duration"> · {{ fmtDur(c.duration) }}</template><template v-if="c.uploader"> · {{ c.uploader }}</template>
      </div>
    </div>
    <CardActions
      compact
      :card="c"
      :queue-position="queuePosition"
      @download="emit('download')"
      @unqueue="emit('unqueue')"
      @save="emit('save')"
    />
  </li>
</template>
