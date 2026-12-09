<template>
  <div
    class="w-full min-w-[200px] max-w-[320px] rounded-md px-2 py-1.5 transition-colors"
    :class="
      state === 'playing'
        ? 'bg-surface-blue-1 ring-1 ring-inset ring-outline-blue-2'
        : ''
    "
    data-testid="ziwo-recording"
  >
    <div v-if="!recordingsEnabled" class="flex flex-wrap items-center gap-2">
      <button
        type="button"
        class="flex size-7 shrink-0 cursor-not-allowed items-center justify-center rounded-full bg-surface-gray-2 text-ink-gray-4 opacity-60"
        :disabled="!recordingsEnabled"
        :aria-label="buttonLabel"
        :aria-pressed="false"
        data-testid="ziwo-recording-toggle"
        @click="onToggle"
      >
        <LucidePlay class="size-3.5 translate-x-[0.5px] fill-current" />
      </button>
      <span
        class="text-p-xs text-ink-gray-5"
        :title="unavailableReason"
        data-testid="ziwo-recording-unavailable"
      >
        {{ __("Recording playback is not set up") }}
      </span>
    </div>

    <div v-else class="space-y-1">
      <div class="flex items-center gap-1.5">
        <button
          v-if="isLoaded"
          type="button"
          class="relative flex size-6 shrink-0 items-center justify-center rounded-full text-ink-gray-6 transition-colors hover:bg-surface-gray-2 hover:text-ink-gray-9 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-blue-3"
          :aria-label="__('Back 10 seconds')"
          :title="__('Back 10 seconds')"
          data-testid="ziwo-recording-back"
          @click="onSkip(-10)"
        >
          <LucideRotateCcw class="size-4" />
          <span
            class="pointer-events-none absolute inset-0 flex items-center justify-center pt-[1px] text-[7px] font-bold leading-none tabular-nums"
            aria-hidden="true"
          >
            10
          </span>
        </button>

        <button
          type="button"
          class="flex size-7 shrink-0 items-center justify-center rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-blue-3"
          :class="
            state === 'playing'
              ? 'bg-surface-blue-6 text-white hover:bg-surface-blue-7'
              : 'bg-surface-gray-2 text-ink-gray-8 hover:bg-surface-gray-3'
          "
          :disabled="!recordingsEnabled"
          :aria-busy="state === 'loading'"
          :aria-label="buttonLabel"
          :aria-pressed="state === 'playing'"
          :title="buttonLabel"
          data-testid="ziwo-recording-toggle"
          @click="onToggle"
        >
          <LucideLoaderCircle
            v-if="state === 'loading'"
            class="size-3.5 animate-spin"
          />
          <LucidePause
            v-else-if="state === 'playing'"
            class="size-3.5 fill-current"
          />
          <LucidePlay
            v-else
            class="size-3.5 translate-x-[0.5px] fill-current"
          />
        </button>

        <button
          v-if="isLoaded"
          type="button"
          class="relative flex size-6 shrink-0 items-center justify-center rounded-full text-ink-gray-6 transition-colors hover:bg-surface-gray-2 hover:text-ink-gray-9 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-blue-3"
          :aria-label="__('Forward 10 seconds')"
          :title="__('Forward 10 seconds')"
          data-testid="ziwo-recording-forward"
          @click="onSkip(10)"
        >
          <LucideRotateCw class="size-4" />
          <span
            class="pointer-events-none absolute inset-0 flex items-center justify-center pt-[1px] text-[7px] font-bold leading-none tabular-nums"
            aria-hidden="true"
          >
            10
          </span>
        </button>

        <div
          ref="track"
          dir="ltr"
          role="slider"
          tabindex="0"
          class="group relative flex h-5 min-w-[72px] flex-1 cursor-pointer touch-none select-none items-center focus:outline-none"
          :aria-label="__('Seek recording')"
          :aria-valuemin="0"
          :aria-valuemax="sliderMax"
          :aria-valuenow="Math.round(position)"
          :aria-valuetext="clockLabel"
          data-testid="ziwo-recording-seek"
          @pointerdown="onSeekPointerDown"
          @pointermove="onSeekPointerMove"
          @pointerup="onSeekPointerUp"
          @pointercancel="onSeekPointerCancel"
          @keydown="onSeekKeydown"
        >
          <div
            class="relative h-1.5 w-full rounded-full bg-surface-gray-3 group-focus-visible:ring-2 group-focus-visible:ring-outline-blue-3"
          >
            <div
              class="h-full rounded-full bg-surface-blue-6 transition-[width] duration-75"
              :class="isSeeking ? '!transition-none' : ''"
              :style="{ width: `${progress}%` }"
            />
            <span
              class="pointer-events-none absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-surface-blue-6 shadow-sm ring-2 ring-surface-base transition-transform group-hover:scale-110"
              :style="{ left: `${progress}%` }"
              aria-hidden="true"
            />
          </div>
        </div>
      </div>

      <div class="flex items-center justify-between gap-2 text-p-xs">
        <span
          class="tabular-nums text-ink-gray-6"
          dir="ltr"
          data-testid="ziwo-recording-position"
        >
          {{ clockLabel }}
        </span>

        <div class="flex shrink-0 items-center gap-1">
          <button
            type="button"
            class="rounded-full border border-outline-gray-2 bg-surface-base px-1.5 py-0.5 text-[11px] font-medium leading-tight tabular-nums text-ink-gray-7 transition-colors hover:bg-surface-gray-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-blue-3"
            :aria-label="__('Playback speed: {0}', [speedLabel])"
            :title="__('Change playback speed')"
            data-testid="ziwo-recording-speed"
            @click="onCycleSpeed"
          >
            {{ speedLabel }}
          </button>

          <button
            type="button"
            class="flex size-6 items-center justify-center rounded text-ink-gray-6 transition-colors hover:bg-surface-gray-2 hover:text-ink-gray-9 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-blue-3 disabled:cursor-not-allowed disabled:opacity-50"
            :disabled="downloading"
            :aria-busy="downloading"
            :aria-label="__('Download recording')"
            :title="__('Download recording')"
            data-testid="ziwo-recording-download"
            @click="onDownload"
          >
            <LucideLoaderCircle
              v-if="downloading"
              class="size-3.5 animate-spin"
            />
            <LucideDownload v-else class="size-3.5" />
          </button>
        </div>
      </div>

      <p
        v-if="state === 'none'"
        class="text-p-xs text-ink-gray-5"
        role="status"
        data-testid="ziwo-recording-none"
      >
        {{ message }}
      </p>
      <p
        v-else-if="state === 'error'"
        class="text-p-xs text-ink-red-6"
        role="alert"
        data-testid="ziwo-recording-error"
      >
        {{ message }}
      </p>
    </div>

    <!--
      The audio is a Blob this component downloaded through the authenticated Helpdesk endpoint;
      the source is a blob: address of this page, never a provider address. It has no native
      controls: the transport and scrubber controls above drive playback.
    -->
    <audio
      v-if="objectUrl"
      ref="audio"
      class="hidden"
      preload="auto"
      :src="objectUrl"
      @loadedmetadata="onLoadedMetadata"
      @durationchange="onDurationChange"
      @play="onPlaying"
      @pause="onPaused"
      @ended="onEnded"
      @timeupdate="onTime"
      @error="onMediaError"
    />
  </div>
</template>

<script setup lang="ts">
import {
  formatPlayerClock,
  loadRecording,
  nextPlaybackSpeed,
  playbackSlot,
  progressPercent,
  recordingDownloadFilename,
  seekRatioToTime,
  stepSeekTime,
  validDuration,
  type FetchLike,
  type PlaybackSpeed,
  type RecordingFetchError,
} from "@/composables/ziwoCall/recording";
import { useTelephonyStore } from "@/stores/telephony";
import { __ } from "@/translation";
import { storeToRefs } from "pinia";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import LucideDownload from "~icons/lucide/download";
import LucideLoaderCircle from "~icons/lucide/loader-circle";
import LucidePause from "~icons/lucide/pause";
import LucidePlay from "~icons/lucide/play";
import LucideRotateCcw from "~icons/lucide/rotate-ccw";
import LucideRotateCw from "~icons/lucide/rotate-cw";

/**
 * `call` is the local call-log name from the call history, never a provider id or address.
 * `duration` is an optional fallback length in seconds shown while idle until metadata loads.
 */
const props = defineProps<{
  call: string;
  duration?: number | null;
}>();

const emit = defineEmits<{
  "playing-change": [playing: boolean];
}>();

type PlayerState = "idle" | "loading" | "ready" | "playing" | "none" | "error";

const store = useTelephonyStore();
const { isZiwoRecordingsEnabled: recordingsEnabled, ziwoRecordingsReason } =
  storeToRefs(store);

const state = ref<PlayerState>("idle");
const message = ref("");
const position = ref(0);
const mediaDuration = ref<number | null>(null);
const playbackRate = ref<PlaybackSpeed>(1);
const isSeeking = ref(false);
const downloading = ref(false);
const objectUrl = ref("");
const audio = ref<HTMLAudioElement | null>(null);
const track = ref<HTMLDivElement | null>(null);

let abort: AbortController | null = null;
let inFlight: Promise<boolean> | null = null;
let pendingSeekRatio: number | null = null;
let gone = false;
const slotHandle = { pause: () => audio.value?.pause() };

const isLoaded = computed(
  () => state.value === "ready" || state.value === "playing"
);

const effectiveDuration = computed(
  () => validDuration(mediaDuration.value) ?? validDuration(props.duration)
);

const sliderMax = computed(() =>
  effectiveDuration.value !== null ? Math.ceil(effectiveDuration.value) : 100
);

const progress = computed(() =>
  progressPercent(position.value, effectiveDuration.value)
);

const clockLabel = computed(() =>
  formatPlayerClock(position.value, effectiveDuration.value)
);

const speedLabel = computed(() => `${playbackRate.value}x`);

const unavailableReason = computed(
  () =>
    ziwoRecordingsReason.value ||
    __("A system manager must set up recording playback.")
);

const buttonLabel = computed(() => {
  if (state.value === "loading") return __("Loading recording");
  if (state.value === "playing") return __("Pause recording");
  return __("Play recording");
});

watch(
  () => state.value === "playing",
  (playing) => emit("playing-change", playing)
);

function setFailure(error: unknown) {
  const failure = error as RecordingFetchError;
  message.value = failure?.message || __("The recording could not be loaded.");
  state.value = failure?.kind === "not-found" ? "none" : "error";
}

function applyPlaybackRate() {
  if (audio.value) {
    audio.value.playbackRate = playbackRate.value;
  }
}

function syncMediaDuration() {
  const next = validDuration(audio.value?.duration);
  if (next !== null) {
    mediaDuration.value = next;
  }
}

function applyPendingSeek() {
  if (pendingSeekRatio === null || !audio.value) return;
  const total = validDuration(audio.value.duration);
  if (total === null) return;
  const target = seekRatioToTime(pendingSeekRatio, total);
  pendingSeekRatio = null;
  audio.value.currentTime = target;
  position.value = target;
}

async function download(): Promise<boolean> {
  if (objectUrl.value) return true;
  if (inFlight) return inFlight;

  state.value = "loading";
  message.value = "";
  abort = new AbortController();

  const request = (async () => {
    try {
      const blob = await loadRecording(props.call, {
        // The browser's own fetch, same origin, with the agent's Helpdesk session.
        fetch: window.fetch.bind(window) as unknown as FetchLike,
        signal: abort!.signal,
      });
      if (gone) return false;
      objectUrl.value = URL.createObjectURL(blob);
      state.value = "ready";
      return true;
    } catch (error: any) {
      if (gone || error?.name === "AbortError") return false;
      setFailure(error);
      return false;
    } finally {
      abort = null;
      inFlight = null;
    }
  })();

  inFlight = request;
  return request;
}

async function play(silentFailure = false) {
  await nextTick();
  const element = audio.value;
  if (!element) return;
  applyPlaybackRate();
  if (element.readyState >= 1) {
    syncMediaDuration();
    applyPendingSeek();
  }
  try {
    await element.play();
  } catch {
    // Autoplay rules or a decoding problem. The button is still the way to try again.
    if (!gone && !silentFailure) {
      message.value = __("The recording could not be played.");
      state.value = "error";
    }
  }
}

async function onToggle() {
  if (!recordingsEnabled.value || state.value === "loading") return;
  if (state.value === "playing") {
    audio.value?.pause();
    return;
  }
  if (!objectUrl.value) {
    await download();
    if (!objectUrl.value) return;
  }
  await play();
}

function commitSeek(target: number) {
  position.value = target;
  if (audio.value) {
    audio.value.currentTime = target;
  }
}

function onSkip(delta: number) {
  if (!isLoaded.value || !audio.value) return;
  const target = stepSeekTime(
    audio.value.currentTime,
    delta,
    effectiveDuration.value
  );
  commitSeek(target);
}

function ratioFromPointer(event: PointerEvent): number {
  const el = track.value;
  if (!el) return 0;
  const rect = el.getBoundingClientRect();
  if (!rect.width) return 0;
  return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
}

function onSeekPointerDown(event: PointerEvent) {
  if (!recordingsEnabled.value) return;
  isSeeking.value = true;
  (event.currentTarget as HTMLElement | null)?.setPointerCapture?.(
    event.pointerId
  );
  const ratio = ratioFromPointer(event);
  if (effectiveDuration.value !== null) {
    position.value = seekRatioToTime(ratio, effectiveDuration.value);
  }
}

function onSeekPointerMove(event: PointerEvent) {
  if (!isSeeking.value) return;
  const ratio = ratioFromPointer(event);
  if (effectiveDuration.value !== null) {
    position.value = seekRatioToTime(ratio, effectiveDuration.value);
  }
}

async function onSeekPointerUp(event: PointerEvent) {
  if (!isSeeking.value) return;
  const ratio = ratioFromPointer(event);
  isSeeking.value = false;

  if (objectUrl.value && audio.value) {
    const target = seekRatioToTime(ratio, effectiveDuration.value);
    commitSeek(target);
    return;
  }

  pendingSeekRatio = ratio;
  const ok = await download();
  if (!ok || gone) {
    pendingSeekRatio = null;
    return;
  }
  await nextTick();
  if (audio.value && audio.value.readyState >= 1) {
    syncMediaDuration();
    applyPendingSeek();
  }
  await play(true);
}

function onSeekPointerCancel() {
  if (!isSeeking.value) return;
  isSeeking.value = false;
  position.value = audio.value?.currentTime ?? 0;
}

function onSeekKeydown(event: KeyboardEvent) {
  if (!isLoaded.value || !audio.value) return;
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    commitSeek(stepSeekTime(position.value, -5, effectiveDuration.value));
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    commitSeek(stepSeekTime(position.value, 5, effectiveDuration.value));
  } else if (event.key === "Home") {
    event.preventDefault();
    commitSeek(0);
  } else if (event.key === "End" && effectiveDuration.value !== null) {
    event.preventDefault();
    commitSeek(effectiveDuration.value);
  }
}

function onCycleSpeed() {
  playbackRate.value = nextPlaybackSpeed(playbackRate.value);
  applyPlaybackRate();
}

async function onDownload() {
  if (!recordingsEnabled.value || downloading.value) return;
  downloading.value = true;
  try {
    if (!objectUrl.value) {
      const ok = await download();
      if (!ok || !objectUrl.value || gone) return;
    }
    const link = document.createElement("a");
    link.href = objectUrl.value;
    link.download = recordingDownloadFilename(props.call);
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    downloading.value = false;
  }
}

function onLoadedMetadata() {
  syncMediaDuration();
  applyPlaybackRate();
  applyPendingSeek();
}

function onDurationChange() {
  syncMediaDuration();
  applyPendingSeek();
}

function onPlaying() {
  applyPlaybackRate();
  playbackSlot.claim(slotHandle);
  state.value = "playing";
}

function onPaused() {
  // `ended` fires pause too; keep the finished state in that case.
  if (state.value === "playing") state.value = "ready";
}

function onEnded() {
  playbackSlot.release(slotHandle);
  position.value = 0;
  if (audio.value) audio.value.currentTime = 0;
  state.value = "ready";
}

function onTime() {
  if (isSeeking.value) return;
  position.value = audio.value?.currentTime ?? 0;
}

function onMediaError() {
  playbackSlot.release(slotHandle);
  if (gone) return;
  message.value = __("This recording could not be played in your browser.");
  state.value = "error";
}

onBeforeUnmount(() => {
  gone = true;
  abort?.abort();
  audio.value?.pause();
  playbackSlot.release(slotHandle);
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value);
  objectUrl.value = "";
  emit("playing-change", false);
});
</script>
