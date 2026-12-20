<template>
  <section
    class="channel-reply flex max-h-[60vh] flex-col overflow-hidden"
    :aria-label="__('Reply')"
    :data-channel-mode="resolved.mode"
  >
    <!-- The lookup is still running. The email composer is never a fallback. -->
    <div
      v-if="resolved.mode === 'checking'"
      class="mx-6 md:mx-5 flex items-center gap-2 border-t py-5 text-p-sm text-ink-gray-5"
      role="status"
      data-testid="channel-checking"
    >
      <LoadingIndicator class="size-4" />
      <span>{{ __("Checking how to reach this customer...") }}</span>
    </div>

    <!-- Replies are off for this conversation. Nothing can be typed or sent. -->
    <div
      v-else-if="resolved.mode === 'unavailable'"
      class="min-h-0 flex-1 overflow-y-auto border-t px-6 py-4 md:px-5"
      data-testid="channel-unavailable"
    >
      <ChannelRecipient
        v-if="resolved.descriptor"
        :descriptor="resolved.descriptor"
        class="mb-3"
      />
      <div
        class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-3 text-ink-amber-8"
        role="alert"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        <div class="min-w-0 text-p-sm">
          <p class="font-medium">{{ __(unavailableCopy.title) }}</p>
          <p class="mt-0.5">{{ __(unavailableCopy.detail) }}</p>
          <router-link
            v-if="currentTicket"
            class="mt-1.5 inline-block font-medium underline"
            :to="{ name: 'TicketAgent', params: { ticketId: currentTicket } }"
            data-testid="channel-current-ticket"
          >
            {{ __("Open ticket #{0}", [currentTicket]) }}
          </router-link>
        </div>
      </div>
      <div class="mt-3 flex justify-end">
        <Button :label="__('Close')" @click="emit('discard')" />
      </div>
    </div>

    <!-- WhatsApp-style reply: read-only recipient, one text box, no email fields. -->
    <template v-else-if="resolved.mode === 'channel'">
      <div
        class="min-h-0 flex-1 overflow-y-auto border-t px-6 pb-3 pt-3 md:px-5 flex flex-col gap-2"
        data-testid="channel-reply-body"
      >
        <div class="flex flex-wrap items-center justify-between gap-2">
          <ChannelRecipient
            :descriptor="resolved.descriptor"
            class="min-w-0 flex-1"
          />
          <Button
            v-if="replyView.showTemplateToggle"
            type="button"
            size="sm"
            :variant="replyView.showTemplateForm ? 'ghost' : 'subtle'"
            :label="
              replyView.showTemplateForm
                ? __('Back to free-form reply')
                : __('Use approved template')
            "
            :disabled="templateSending || busy"
            data-testid="channel-template-toggle"
            @click="useTemplate = !useTemplate"
          />
        </div>

        <!-- Why sending is off, and what to do next -->
        <div
          v-if="!resolved.canSend"
          class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-3 text-ink-amber-8"
          role="status"
          data-testid="channel-hold"
        >
          <LucideTriangleAlert
            class="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          <div class="min-w-0 text-p-sm">
            <p class="font-medium">{{ __(holdCopy.title) }}</p>
            <p class="mt-0.5">{{ __(holdCopy.detail) }}</p>
          </div>
        </div>
        <form
          v-if="replyView.showTemplateForm"
          class="flex flex-col gap-2.5 rounded-4 border border-outline-gray-2 p-3"
          data-testid="channel-template"
          @submit.prevent="sendTemplate"
        >
          <label class="flex flex-col gap-1 text-p-sm text-ink-gray-7">
            <span>{{ __("Approved template") }}</span>
            <select
              v-model="templateKey"
              :disabled="templateSending"
              class="min-h-9 w-full rounded-4 border border-outline-gray-2 bg-surface-base px-2.5 py-1.5 text-base leading-normal text-ink-gray-8 transition-colors hover:border-outline-gray-3 focus:border-outline-gray-4 focus:shadow-sm focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              data-testid="channel-template-select"
            >
              <option
                v-for="item in templates"
                :key="item.name + '|' + item.language"
                :value="item.name + '|' + item.language"
              >
                {{ item.label }}
              </option>
            </select>
          </label>
          <label
            v-for="index in templateParameterCount"
            :key="index"
            class="flex flex-col gap-1 text-p-sm text-ink-gray-7"
          >
            <span>{{ __("Parameter {0}", [String(index)]) }}</span>
            <input
              v-model="templateParameters[index - 1]"
              dir="auto"
              :disabled="templateSending"
              :placeholder="__('Value for {{{0}}}', [String(index)])"
              class="min-h-9 w-full rounded-4 border border-outline-gray-2 bg-surface-base px-2.5 py-1.5 text-base leading-normal text-ink-gray-8 placeholder-ink-gray-4 transition-colors hover:border-outline-gray-3 focus:border-outline-gray-4 focus:shadow-sm focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
              :data-testid="'channel-template-param-' + index"
            />
          </label>
          <div
            v-if="selectedTemplate && selectedTemplate.body"
            class="rounded-4 border border-outline-gray-2 bg-surface-gray-1 p-2.5"
            data-testid="channel-template-preview"
          >
            <div class="mb-1 flex items-center justify-between gap-2">
              <span class="text-xs font-medium text-ink-gray-6">
                {{ __("Message preview") }}
              </span>
              <span
                v-if="selectedTemplate.language"
                class="rounded bg-surface-gray-2 px-1.5 py-0.5 text-[11px] font-medium text-ink-gray-6"
              >
                {{ selectedTemplate.language }}
              </span>
            </div>
            <p
              :dir="templatePreviewDir"
              :class="[
                'max-h-44 overflow-y-auto whitespace-pre-wrap break-words text-p-sm text-ink-gray-8',
                templatePreviewIsRtl ? 'text-right' : '',
              ]"
              data-testid="channel-template-preview-body"
            >
              {{ templatePreviewText }}
            </p>
          </div>
          <p
            v-if="templateSuccess"
            class="rounded-4 bg-surface-green-2 px-2.5 py-2 text-p-sm text-ink-green-7"
            role="status"
            data-testid="channel-template-success"
          >
            {{ templateSuccess }}
          </p>
          <p
            v-if="templateError"
            class="rounded-4 bg-surface-red-1 px-2.5 py-2 text-p-sm text-ink-red-6"
            role="alert"
            data-testid="channel-template-error"
          >
            {{ templateError }}
          </p>
          <button type="submit" class="sr-only" tabindex="-1" aria-hidden="true" />
        </form>
        <p
          v-else-if="templateSuccess"
          class="rounded-4 bg-surface-green-2 px-2.5 py-2 text-p-sm text-ink-green-7"
          role="status"
          data-testid="channel-template-success"
        >
          {{ templateSuccess }}
        </p>

        <template v-if="replyView.showFreeForm">
          <div
            v-if="resolved.canSend && resolved.descriptor.capabilities.media"
            class="flex flex-col gap-2"
          >
            <div class="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                theme="gray"
                variant="ghost"
                size="sm"
                icon-left="lucide-paperclip"
                :label="__('Attach file')"
                :disabled="busy || Boolean(state.pending)"
                data-testid="channel-attach"
                @click="openFilePicker"
              />
              <input
                ref="fileRef"
                type="file"
                tabindex="-1"
                aria-hidden="true"
                :accept="fileAccept"
                class="sr-only"
                data-testid="channel-file"
                @change="onFile"
              />
              <span v-if="mediaLimitLabel" class="text-p-xs text-ink-gray-5">
                {{ mediaLimitLabel }}
              </span>
            </div>
            <div
              v-if="staged"
              class="flex items-center gap-3 rounded-4 border border-outline-gray-2 p-2"
              data-testid="channel-attachment-preview"
            >
              <img
                v-if="previewUrl"
                :src="previewUrl"
                alt=""
                class="h-14 w-14 shrink-0 rounded object-cover"
              />
              <div class="min-w-0 flex-1">
                <p dir="auto" class="truncate text-p-sm text-ink-gray-8">
                  {{ staged.name }}
                </p>
                <p class="text-p-xs text-ink-gray-5">
                  {{ formatSize(staged.size) }}
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                :label="__('Replace')"
                :disabled="busy || Boolean(state.pending)"
                data-testid="channel-attachment-replace"
                @click="openFilePicker"
              />
              <Button
                type="button"
                size="sm"
                variant="ghost"
                theme="red"
                :label="__('Remove')"
                :disabled="busy || Boolean(state.pending)"
                data-testid="channel-attachment-remove"
                @click="removeAttachment"
              />
            </div>
          </div>
          <p
            v-if="uploading"
            class="text-p-sm text-ink-gray-6"
            role="status"
            data-testid="channel-upload-progress"
          >
            {{ __("Uploading attachment...") }}
          </p>
          <p
            v-if="uploadError"
            class="text-p-sm text-ink-red-6"
            role="alert"
            data-testid="channel-file-error"
          >
            {{ uploadError }}
          </p>
          <p
            v-if="windowHint"
            class="text-p-xs text-ink-gray-5"
            data-testid="channel-window"
          >
            {{ windowHint }}
          </p>

          <!-- Result of the last attempt (live region: announced, never stolen focus) -->
          <div aria-live="polite" class="flex flex-col gap-2">
            <div
              v-if="blockedCopy"
              class="rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
              data-testid="channel-notice-blocked"
            >
              <p class="font-medium">{{ __(blockedCopy.title) }}</p>
              <p class="mt-0.5">{{ __(blockedCopy.detail) }}</p>
              <p class="mt-0.5">{{ __("Your text is kept below.") }}</p>
            </div>
            <div
              v-else-if="state.notice?.kind === 'conflict'"
              class="rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
              data-testid="channel-notice-conflict"
            >
              <p class="font-medium">{{ __("This reply was not sent") }}</p>
              <p class="mt-0.5">
                {{
                  __(
                    "This request key already belongs to different details. The unresolved request is kept. Check its status, then discard it only after you confirm it was not sent."
                  )
                }}
              </p>
              <div class="mt-2 flex flex-wrap gap-2">
                <Button size="sm" :label="__('Check status')" @click="check" />
                <Button
                  v-if="resolutionNeeded"
                  size="sm"
                  :label="__('Restore text')"
                  @click="restore"
                />
                <Button
                  size="sm"
                  variant="subtle"
                  theme="red"
                  :label="__('Discard request')"
                  @click="discardRequest"
                />
              </div>
            </div>
            <div
              v-else-if="state.notice?.kind === 'rejected'"
              class="rounded-4 bg-surface-red-1 p-3 text-p-sm text-ink-red-6"
              role="alert"
              data-testid="channel-notice-rejected"
            >
              <p class="font-medium">{{ __("This reply was not sent") }}</p>
              <ul class="mt-0.5 list-inside list-disc">
                <li
                  v-for="(line, i) in state.notice.messages"
                  :key="i"
                  dir="auto"
                >
                  {{ line }}
                </li>
              </ul>
              <p class="mt-0.5">{{ __("Your text is kept below.") }}</p>
            </div>
            <div
              v-else-if="state.phase === 'confirming'"
              class="flex items-center gap-2 rounded-4 bg-surface-gray-2 p-3 text-p-sm text-ink-gray-7"
              role="status"
              data-testid="channel-notice-saving"
            >
              <LoadingIndicator class="size-4 shrink-0" />
              <span>{{ __("Reply saved. Waiting for its status...") }}</span>
            </div>
            <div
              v-else-if="state.phase === 'unconfirmed' || resolutionNeeded"
              class="rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
              role="alert"
              data-testid="channel-notice-unconfirmed"
            >
              <p class="font-medium">
                {{ __("We could not confirm that this reply was received") }}
              </p>
              <p class="mt-0.5">
                {{
                  resolutionNeeded
                    ? __(
                        "You changed the text of a reply that is still unconfirmed. Restore it to try again, or discard it to write a new one."
                      )
                    : __(
                        "It may already have been saved. Trying again is safe: it will not be sent twice."
                      )
                }}
              </p>
              <div class="mt-2 flex flex-wrap gap-2">
                <Button
                  v-if="!resolutionNeeded"
                  size="sm"
                  :label="__('Try again')"
                  :disabled="!canSubmit"
                  :loading="state.phase === 'sending'"
                  @click="submit"
                />
                <Button
                  v-else
                  size="sm"
                  :label="__('Restore text')"
                  @click="restore"
                />
                <Button size="sm" :label="__('Check status')" @click="check" />
                <Button
                  size="sm"
                  variant="subtle"
                  theme="red"
                  :label="__('Discard request')"
                  @click="discardRequest"
                />
              </div>
            </div>
          </div>

          <textarea
            ref="textareaRef"
            v-model="draft"
            dir="auto"
            rows="4"
            class="block max-h-[30vh] min-h-20 w-full resize-y rounded-4 border border-outline-gray-2 bg-surface-base px-2.5 py-1.5 text-p-sm text-ink-gray-8 placeholder-ink-gray-4 transition-colors hover:border-outline-gray-3 focus:border-outline-gray-4 focus:shadow-sm focus:outline-none focus:ring-0 disabled:cursor-not-allowed disabled:opacity-60"
            :placeholder="placeholder ? __(placeholder) : ''"
            :aria-label="__('Message to the customer')"
            :disabled="!resolved.canSend || busy"
            :aria-invalid="tooLong"
            data-testid="channel-textarea"
            @keydown.ctrl.enter.prevent="submit"
            @keydown.meta.enter.prevent="submit"
          />
          <p
            v-if="showCounter"
            class="text-end text-p-xs"
            :class="tooLong ? 'text-ink-red-6' : 'text-ink-gray-5'"
            data-testid="channel-counter"
          >
            {{ length }} / {{ maxLength }}
          </p>
        </template>
      </div>

      <div
        class="shrink-0 border-t border-outline-gray-1 bg-surface-base px-6 py-2.5 md:px-5 flex items-center justify-between gap-2"
        data-testid="channel-reply-actions"
      >
        <p class="hidden text-p-xs text-ink-gray-5 sm:block">
          {{ __("Visible to the customer") }}
        </p>
        <div class="ms-auto flex items-center gap-x-2">
          <Button :label="__('Discard')" @click="discard" />
          <template v-if="replyView.showTemplateForm">
            <Button
              v-if="resolved.canSend"
              type="button"
              variant="subtle"
              :label="__('Cancel template')"
              :disabled="templateSending"
              data-testid="channel-template-cancel"
              @click="useTemplate = false"
            />
            <Button
              type="button"
              variant="solid"
              :label="templateSending ? __('Sending...') : __('Send template')"
              :loading="templateSending"
              :disabled="
                !templateReady || templateSending || state.phase === 'sending'
              "
              data-testid="channel-template-send"
              @click="sendTemplate"
            />
          </template>
          <template v-else-if="replyView.showFreeForm">
            <Button
              variant="subtle"
              :label="__('Reply and wait for customer')"
              :disabled="!canSubmit"
              :loading="busy || state.phase === 'sending'"
              data-testid="channel-reply-and-wait"
              @click="submit(true)"
            />
            <Button
              variant="solid"
              :label="label"
              :disabled="!canSubmit"
              :loading="busy || state.phase === 'sending'"
              data-testid="channel-send"
              @click="submit(false)"
            />
          </template>
        </div>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import {
  areTemplateParametersComplete,
  AttachmentComposer,
  attachmentChoiceError,
  formatWindowLeft,
  isRtlTemplateLanguage,
  reasonCopy,
  renderChannelTemplatePreview,
  resolveChannelReplyView,
  templateSendFeedback,
  useTicketChannel,
  type StagedAttachment,
} from "@/composables/ticketChannel";
import { __ } from "@/translation";
import { useNow } from "@vueuse/core";
import { Button, LoadingIndicator, toast } from "frappe-ui";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";
import ChannelRecipient from "./ChannelRecipient.vue";

const props = defineProps<{
  ticketId: string;
  label: string;
  placeholder?: string;
}>();

const emit = defineEmits<{ submit: []; discard: [] }>();

const channel = useTicketChannel(() => props.ticketId);
const resolved = channel.mode;
const state = channel.reply;
const textareaRef = ref<HTMLTextAreaElement | null>(null);
const resolutionNeeded = ref(false);

const draft = computed({
  get: () => state.value.draft,
  set: (value: string) => {
    resolutionNeeded.value = false;
    channel.setDraft(value);
  },
});

const maxLength = computed(() =>
  resolved.value.mode === "channel"
    ? resolved.value.descriptor.reply.max_length
    : null
);
const length = computed(() => Array.from(draft.value).length);
const tooLong = computed(() =>
  Boolean(maxLength.value && length.value > maxLength.value)
);
const showCounter = computed(
  () =>
    Boolean(maxLength.value) &&
    length.value >= (maxLength.value as number) * 0.8
);

const canSubmit = computed(
  () =>
    resolved.value.mode === "channel" &&
    resolved.value.canSend &&
    state.value.phase !== "sending" &&
    state.value.phase !== "confirming" &&
    !busy.value &&
    !tooLong.value &&
    (draft.value.trim().length > 0 ||
      Boolean(staged.value) ||
      Boolean(state.value.pending?.file))
);

const providerLabel = computed(() => {
  if (
    resolved.value.mode === "channel" ||
    resolved.value.mode === "unavailable"
  ) {
    return resolved.value.descriptor?.label || "Conversation";
  }
  return "Conversation";
});
const WHATSAPP_ACCEPT =
  "image/jpeg,image/png,audio/aac,audio/amr,audio/mpeg,audio/mp4,audio/ogg,video/mp4,video/3gpp,text/plain,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.openxmlformats-officedocument.presentationml.presentation";
const fileAccept = computed(() => {
  if (resolved.value.mode !== "channel") return WHATSAPP_ACCEPT;
  const accept = resolved.value.descriptor.capabilities.accept;
  return accept && accept.length ? accept.join(",") : WHATSAPP_ACCEPT;
});
const unavailableCopy = computed(() =>
  resolved.value.mode === "unavailable"
    ? reasonCopy(resolved.value.reason, providerLabel.value)
    : reasonCopy(null, providerLabel.value)
);
const holdCopy = computed(() => {
  if (resolved.value.mode !== "channel")
    return reasonCopy(null, providerLabel.value);
  if (
    resolved.value.holdReason === "template_required" &&
    !(resolved.value.descriptor.templates || []).length
  ) {
    return reasonCopy("no_approved_template", providerLabel.value);
  }
  return reasonCopy(resolved.value.holdReason, providerLabel.value);
});
const templates = computed(() =>
  resolved.value.mode === "channel"
    ? resolved.value.descriptor.templates || []
    : []
);
const useTemplate = ref(false);
const replyView = computed(() =>
  resolveChannelReplyView({
    canSend: resolved.value.mode === "channel" && resolved.value.canSend,
    templateCount: templates.value.length,
    useTemplate: useTemplate.value,
  })
);
const templateKey = ref("");
const templateParameters = ref<string[]>([]);
const templateSending = ref(false);
const templateError = ref("");
const templateSuccess = ref("");
const fileRef = ref<HTMLInputElement | null>(null);
const uploadError = ref("");
const busy = ref(false);
const uploading = ref(false);
const staged = ref<StagedAttachment | null>(null);
const previewUrl = ref("");
const localFiles = new Map<string, File>();
let editorFlight: Promise<boolean> | null = null;
const awaitingResult = ref(false);
const waitForCustomer = ref(false);

const composer = new AttachmentComposer({
  upload: uploadStagedFile,
  submitText: () => {
    awaitingResult.value = true;
    return channel.submit({ waitForCustomer: waitForCustomer.value });
  },
  submitFile: (file, caption) => {
    awaitingResult.value = true;
    return channel.submitFile(file, caption, {
      waitForCustomer: waitForCustomer.value,
    });
  },
  pendingFile: () => state.value.pending?.file || null,
});
const mediaLimits = computed(() =>
  resolved.value.mode === "channel"
    ? resolved.value.descriptor.capabilities.media_limits || {}
    : {}
);
const mediaLimitLabel = computed(() => {
  const document = mediaLimits.value.document || 0;
  if (document) {
    return __("Documents up to {0} MiB", [
      String(Math.floor(document / 1024 / 1024)),
    ]);
  }
  const image = mediaLimits.value.image || 0;
  return image
    ? __("Images up to {0} MiB", [String(Math.floor(image / 1024 / 1024))])
    : "";
});
const selectedTemplate = computed(() =>
  templates.value.find(
    (item) => `${item.name}|${item.language}` === templateKey.value
  )
);
const templateParameterCount = computed(
  () => selectedTemplate.value?.parameter_count || 0
);
const templatePreviewIsRtl = computed(() =>
  isRtlTemplateLanguage(selectedTemplate.value?.language)
);
const templatePreviewDir = computed(() =>
  templatePreviewIsRtl.value ? "rtl" : "auto"
);
const templatePreviewText = computed(() =>
  renderChannelTemplatePreview(
    selectedTemplate.value?.body,
    templateParameters.value
  )
);
const templateReady = computed(() => {
  if (!selectedTemplate.value) return false;
  return areTemplateParametersComplete(
    templateParameterCount.value,
    templateParameters.value
  );
});

watch(
  templates,
  (list) => {
    if (!list.length) {
      templateKey.value = "";
      return;
    }
    const stillValid = list.some(
      (item) => `${item.name}|${item.language}` === templateKey.value
    );
    if (!stillValid) {
      templateKey.value = `${list[0].name}|${list[0].language}`;
    }
  },
  { immediate: true }
);

watch(
  () =>
    selectedTemplate.value
      ? `${selectedTemplate.value.name}|${selectedTemplate.value.language}|${selectedTemplate.value.parameter_count || 0}`
      : "",
  () => {
    const count = selectedTemplate.value?.parameter_count || 0;
    templateParameters.value = Array.from({ length: count }, () => "");
    templateError.value = "";
    templateSuccess.value = "";
  },
  { immediate: true }
);

async function sendTemplate() {
  if (templateSending.value) return;
  const chosen = selectedTemplate.value;
  if (!chosen) {
    templateError.value = __("Select an approved template.");
    return;
  }
  if (
    !areTemplateParametersComplete(
      chosen.parameter_count || 0,
      templateParameters.value
    )
  ) {
    templateError.value = __(
      "Fill in all required template parameters before sending."
    );
    return;
  }
  templateSending.value = true;
  templateError.value = "";
  templateSuccess.value = "";
  try {
    const params = templateParameters.value
      .slice(0, chosen.parameter_count || 0)
      .map((value) => value.trim());
    const outcome = await channel.submitTemplate(
      chosen.name,
      chosen.language,
      params
    );
    const feedback = templateSendFeedback({
      outcomeKind: outcome.kind,
      notice: state.value.notice,
      providerLabel: providerLabel.value,
    });
    if (feedback.status === "success") {
      if (feedback.clearParameters) {
        templateParameters.value = Array.from(
          { length: chosen.parameter_count || 0 },
          () => ""
        );
      }
      templateSuccess.value = __(feedback.detail);
      useTemplate.value = false;
      toast.success(__(feedback.title));
      if (feedback.shouldRefresh) {
        await channel.refresh().catch(() => null);
      }
    } else if (feedback.status === "info") {
      templateError.value = __(feedback.detail);
      toast.warning(__(feedback.title));
      if (feedback.shouldRefresh) {
        await channel.refresh().catch(() => null);
      }
    } else {
      templateError.value = __(feedback.detail);
      toast.error(__(feedback.title));
    }
  } catch (err) {
    const rawMsg =
      (err as { messages?: string[]; message?: string } | null)?.messages?.[0] ||
      (err as { message?: string } | null)?.message ||
      __("The template could not be sent. Please try again.");
    const cleanMsg = String(rawMsg).replace(/<[^>]*>/g, "").trim();
    templateError.value = cleanMsg;
    toast.error(__("Template could not be sent"));
  } finally {
    templateSending.value = false;
  }
}

function openFilePicker() {
  if (busy.value || state.value.pending) return;
  fileRef.value?.click();
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`;
}

function revokePreview() {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
  previewUrl.value = "";
}

function rememberStaged(file: File) {
  const token = `${file.name}:${file.size}:${file.lastModified}:${
    crypto.randomUUID?.() ?? Math.random().toString(36).slice(2)
  }`;
  const previous = staged.value?.token;
  if (previous && previous !== token) localFiles.delete(previous);
  localFiles.set(token, file);
  composer.stage({
    token,
    name: file.name,
    size: file.size,
    type: file.type,
  });
  staged.value = composer.staged ? { ...composer.staged } : null;
  revokePreview();
  if (file.type.startsWith("image/"))
    previewUrl.value = URL.createObjectURL(file);
}

function removeAttachment() {
  if (busy.value || state.value.pending) return;
  const token = staged.value?.token;
  if (token) localFiles.delete(token);
  composer.remove();
  staged.value = null;
  revokePreview();
  uploadError.value = "";
}

function onFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  uploadError.value = "";
  const accept =
    resolved.value.mode === "channel" &&
    resolved.value.descriptor.capabilities.accept?.length
      ? resolved.value.descriptor.capabilities.accept
      : WHATSAPP_ACCEPT.split(",");
  const choice = attachmentChoiceError(file, accept, mediaLimits.value);
  if (choice === "type") {
    uploadError.value = __(
      "Only a supported file can be sent. This one was not added."
    );
    return;
  }
  if (choice === "size") {
    const kind = file.type.startsWith("image/")
      ? "image"
      : file.type.startsWith("audio/")
      ? "audio"
      : file.type.startsWith("video/")
      ? "video"
      : "document";
    const limit = mediaLimits.value[kind] || 0;
    uploadError.value = __(
      "This file is larger than the configured {0} MiB limit.",
      [String(Math.floor(limit / 1024 / 1024))]
    );
    return;
  }
  if (choice) {
    uploadError.value = __("File uploads are not configured for this channel.");
    return;
  }
  rememberStaged(file);
}

async function uploadStagedFile(token: string) {
  const file = localFiles.get(token);
  const ticketId = props.ticketId;
  if (!file || !ticketId) throw new Error("missing");
  uploading.value = true;
  try {
    const body = new FormData();
    body.append("file", file, file.name);
    body.append("is_private", "1");
    body.append("doctype", "HD Ticket");
    body.append("docname", ticketId);
    body.append("folder", "Home/Attachments");
    const response = await fetch("/api/method/upload_file", {
      method: "POST",
      body,
      headers: {
        "X-Frappe-CSRF-Token":
          (window as unknown as { csrf_token?: string }).csrf_token || "",
      },
    });
    if (!response.ok) throw new Error("upload failed");
    const payload = await response.json();
    const name = payload?.message?.name;
    if (!name || typeof name !== "string") throw new Error("upload failed");
    return name;
  } finally {
    uploading.value = false;
  }
}

function clearLocalAttachment() {
  const token = staged.value?.token;
  if (token) localFiles.delete(token);
  composer.clearAfterConfirmation();
  staged.value = null;
  revokePreview();
}

watch(
  () => props.ticketId,
  () => {
    clearLocalAttachment();
    uploadError.value = "";
    templateError.value = "";
    templateSuccess.value = "";
    useTemplate.value = false;
    awaitingResult.value = false;
  }
);

onBeforeUnmount(revokePreview);
const currentTicket = computed(() =>
  resolved.value.mode === "unavailable"
    ? resolved.value.descriptor?.current_ticket
    : null
);

const blockedCopy = computed(() => {
  const notice = state.value.notice;
  if (notice?.kind !== "blocked") return null;
  const copy = reasonCopy(notice.reason, providerLabel.value);
  const known =
    notice.reason && copy.title !== reasonCopy(null, providerLabel.value).title;
  return known || !notice.message
    ? copy
    : { title: copy.title, detail: notice.message };
});

// The window text counts down in the browser from the time it was read.
const now = useNow({ interval: 30_000 });
const readAt = ref(Date.now());
watch(
  () => (resolved.value.mode === "channel" ? resolved.value.descriptor : null),
  () => {
    readAt.value = Date.now();
  },
  { immediate: true }
);
const windowHint = computed(() => {
  if (resolved.value.mode !== "channel") return "";
  const left = resolved.value.descriptor.window.seconds_left;
  if (!(left > 0)) return "";
  const remaining = left - (now.value.getTime() - readAt.value) / 1000;
  return remaining > 0
    ? __("You can reply freely for {0} more.", [formatWindowLeft(remaining)])
    : "";
});

function submit(wait = false) {
  if (editorFlight) return editorFlight;
  waitForCustomer.value = wait;
  if (!canSubmit.value) return false;
  busy.value = true;
  editorFlight = runSubmit().finally(() => {
    editorFlight = null;
    busy.value = false;
  });
  return editorFlight;
}

async function runSubmit() {
  uploadError.value = "";
  const outcome = await composer.send(draft.value);
  if (outcome.kind === "upload_failed") {
    uploadError.value = __(
      "The file could not be uploaded. No message was sent."
    );
    awaitingResult.value = false;
    return false;
  }
  if (outcome.kind === "empty") {
    awaitingResult.value = false;
    return false;
  }
  resolutionNeeded.value = outcome.kind === "needs_resolution";
  if (outcome.kind !== "unconfirmed" && outcome.kind !== "saved") {
    settle();
  }
  return outcome.kind === "confirmed" || outcome.kind === "saved";
}

function settle() {
  const snapshot = state.value;
  if (!awaitingResult.value) return;
  if (snapshot.phase === "idle" && !snapshot.pending) {
    awaitingResult.value = false;
    if (!snapshot.notice) {
      clearLocalAttachment();
      if (!snapshot.draft) emit("submit");
    }
  }
}

// A request that was saved but whose row was not visible yet is settled by the
// next refresh or poll; close the box then.
watch(
  () => [
    state.value.phase,
    state.value.pending,
    state.value.notice,
    state.value.draft,
  ],
  settle
);

async function check() {
  await channel.refresh().catch(() => null);
}

function restore() {
  resolutionNeeded.value = false;
  channel.restorePendingText();
  nextTick(() => textareaRef.value?.focus());
}

async function discardRequest() {
  resolutionNeeded.value = false;
  awaitingResult.value = false;
  await channel.discardPending();
}

async function discard() {
  resolutionNeeded.value = false;
  awaitingResult.value = false;
  useTemplate.value = false;
  clearLocalAttachment();
  await channel.discardDraft();
  emit("discard");
}

function focus() {
  textareaRef.value?.focus();
}

defineExpose({ submit, focus });
</script>
