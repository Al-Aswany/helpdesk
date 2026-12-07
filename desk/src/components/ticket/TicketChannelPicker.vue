<template>
  <div class="flex flex-col gap-3" data-testid="ticket-channel-picker">
    <div class="flex items-center justify-between gap-2">
      <span class="block text-sm text-ink-gray-6">
        {{ __("Channel") }}
        <span class="place-self-center text-ink-red-5"> * </span>
      </span>
      <span
        v-if="contact && loading"
        class="inline-flex items-center gap-1.5 text-xs text-ink-gray-5"
        role="status"
        data-testid="channel-eligibility-loading"
      >
        <LoadingIndicator class="size-3.5" />
        {{ __("Checking outbound options…") }}
      </span>
    </div>

    <div
      v-if="!contact"
      class="rounded-4 border border-outline-gray-1 bg-surface-gray-1 px-3 py-2.5 text-sm text-ink-gray-5"
      data-testid="channel-select-contact-first"
    >
      {{ __("Select a customer first to check Email and WhatsApp availability.") }}
    </div>

    <template v-else>
      <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        <button
          type="button"
          class="flex items-start gap-2.5 rounded-4 border px-3 py-2.5 text-start transition-colors"
          :class="
            channel === 'Email'
              ? 'border-outline-gray-4 bg-surface-gray-2'
              : 'border-outline-gray-1 bg-surface-white hover:border-outline-gray-3'
          "
          :disabled="loading"
          data-testid="channel-option-email"
          @click="selectChannel('Email')"
        >
          <LucideMail
            class="mt-0.5 size-4 shrink-0 text-ink-gray-7"
            aria-hidden="true"
          />
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-2">
              <span class="text-sm font-medium text-ink-gray-9">
                {{ __("Email") }}
              </span>
              <span
                v-if="evaluated.ready"
                class="text-xs font-medium"
                :class="
                  evaluated.email.available
                    ? 'text-ink-green-7'
                    : 'text-ink-amber-7'
                "
              >
                {{
                  evaluated.email.available ? __("Available") : __("Unavailable")
                }}
              </span>
            </div>
            <p
              v-if="evaluated.ready && evaluated.email.address"
              class="mt-0.5 truncate text-xs text-ink-gray-6"
              data-testid="channel-email-address"
            >
              {{ evaluated.email.address }}
            </p>
            <p
              v-else-if="evaluated.ready && !evaluated.email.available"
              class="mt-0.5 text-xs text-ink-amber-8"
            >
              {{ __(evaluated.email.message || "") }}
            </p>
          </div>
        </button>

        <button
          type="button"
          class="flex items-start gap-2.5 rounded-4 border px-3 py-2.5 text-start transition-colors"
          :class="
            channel === 'WhatsApp'
              ? 'border-outline-gray-4 bg-surface-gray-2'
              : 'border-outline-gray-1 bg-surface-white hover:border-outline-gray-3'
          "
          :disabled="loading"
          data-testid="channel-option-whatsapp"
          @click="selectChannel('WhatsApp')"
        >
          <WhatsAppIcon class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div class="min-w-0 flex-1">
            <div class="flex items-center justify-between gap-2">
              <span class="text-sm font-medium text-ink-gray-9">
                {{ __("WhatsApp") }}
              </span>
              <span
                v-if="evaluated.ready"
                class="text-xs font-medium"
                :class="
                  evaluated.whatsapp.available
                    ? 'text-ink-green-7'
                    : 'text-ink-amber-7'
                "
              >
                {{
                  evaluated.whatsapp.available
                    ? __("Available")
                    : __("Unavailable")
                }}
              </span>
            </div>
            <p
              v-if="evaluated.ready && evaluated.whatsapp.phone"
              class="mt-0.5 truncate text-xs text-ink-gray-6"
              data-testid="channel-whatsapp-phone"
            >
              {{ evaluated.whatsapp.phone }}
              <span v-if="evaluated.whatsapp.account">
                · {{ evaluated.whatsapp.account }}
              </span>
            </p>
            <p
              v-else-if="evaluated.ready && !evaluated.whatsapp.available"
              class="mt-0.5 text-xs text-ink-amber-8"
            >
              {{ __(evaluated.whatsapp.message || "") }}
            </p>
          </div>
        </button>
      </div>

      <div
        v-if="loadError"
        class="flex items-start justify-between gap-2 rounded-4 bg-surface-red-2 p-3 text-p-sm text-ink-red-7"
        role="alert"
        data-testid="channel-eligibility-error"
      >
        <span>{{ loadError }}</span>
        <Button
          size="sm"
          variant="ghost"
          :label="__('Retry')"
          @click="fetchEligibility"
        />
      </div>

      <!-- Email inline notice -->
      <div
        v-else-if="channel === 'Email' && evaluated.ready && !evaluated.email.available"
        class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
        role="alert"
        data-testid="channel-email-blocked"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        <span>{{ __(evaluated.email.message || "") }}</span>
      </div>

      <!-- WhatsApp inline notices & template composer -->
      <template v-else-if="channel === 'WhatsApp' && evaluated.ready">
        <div
          v-if="!evaluated.whatsapp.available"
          class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
          role="alert"
          data-testid="channel-whatsapp-blocked"
        >
          <LucideTriangleAlert
            class="mt-0.5 size-4 shrink-0"
            aria-hidden="true"
          />
          <div class="min-w-0">
            <p>{{ __(evaluated.whatsapp.message || "") }}</p>
            <router-link
              v-if="evaluated.whatsapp.existingOpenTicket"
              class="mt-1.5 inline-block font-medium underline"
              :to="{
                name: 'TicketAgent',
                params: { ticketId: evaluated.whatsapp.existingOpenTicket },
              }"
              data-testid="channel-existing-open-ticket"
            >
              {{
                __("Open existing ticket #{0}", [
                  evaluated.whatsapp.existingOpenTicket,
                ])
              }}
            </router-link>
          </div>
        </div>

        <div
          v-else
          class="flex flex-col gap-3 rounded-4 border border-outline-gray-2 p-3"
          data-testid="channel-whatsapp-panel"
        >
          <div
            v-if="!evaluated.whatsapp.windowOpen"
            class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-2.5 text-p-sm text-ink-amber-8"
            role="status"
            data-testid="channel-whatsapp-closed-window"
          >
            <LucideTriangleAlert
              class="mt-0.5 size-4 shrink-0"
              aria-hidden="true"
            />
            <span>
              {{
                __(
                  "Outside the 24-hour Meta reply window. Select an approved WhatsApp template to start this conversation."
                )
              }}
            </span>
          </div>

          <div
            v-else
            class="flex flex-wrap items-center justify-between gap-2 text-p-sm"
          >
            <span class="text-ink-gray-7" data-testid="channel-whatsapp-open-window">
              {{
                __(
                  "The 24-hour WhatsApp reply window is open. Your Description will be sent as a WhatsApp text message."
                )
              }}
            </span>
            <label
              v-if="evaluated.whatsapp.templates.length"
              class="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-ink-gray-8"
            >
              <input
                v-model="useTemplateInOpenWindow"
                type="checkbox"
                class="rounded border-outline-gray-3"
                data-testid="channel-whatsapp-use-template-toggle"
              />
              {{ __("Send an approved template instead") }}
            </label>
          </div>

          <div
            v-if="usingTemplate"
            class="flex flex-col gap-2.5"
            data-testid="channel-whatsapp-template-fields"
          >
            <div
              v-if="!evaluated.whatsapp.templates.length"
              class="rounded-4 bg-surface-amber-2 p-2.5 text-p-sm text-ink-amber-8"
              role="alert"
            >
              {{
                __(
                  "No approved WhatsApp templates are available for this account."
                )
              }}
            </div>
            <template v-else>
              <label class="text-p-sm text-ink-gray-7">
                {{ __("Approved WhatsApp template") }}
                <select
                  v-model="selectedTemplateKey"
                  class="mt-1 h-8 w-full rounded-4 border border-outline-gray-2 bg-surface-base px-2 text-base text-ink-gray-8 focus:border-outline-gray-4 focus:outline-none"
                  data-testid="channel-whatsapp-template-select"
                >
                  <option
                    v-for="item in evaluated.whatsapp.templates"
                    :key="templateKey(item)"
                    :value="templateKey(item)"
                  >
                    {{ item.name }} ({{ item.language }})
                  </option>
                </select>
              </label>

              <label
                v-for="index in parameterCount"
                :key="index"
                class="text-p-sm text-ink-gray-7"
              >
                {{ __("Parameter {0}", [String(index)]) }}
                <input
                  v-model="templateParameters[index - 1]"
                  dir="auto"
                  type="text"
                  maxlength="1024"
                  class="mt-1 h-8 w-full rounded-4 border border-outline-gray-2 bg-surface-base px-2 text-base text-ink-gray-8 placeholder-ink-gray-4 focus:border-outline-gray-4 focus:outline-none"
                  :placeholder="__('Value for parameter {0}', [String(index)])"
                  :data-testid="'channel-whatsapp-param-' + index"
                />
              </label>

              <div
                v-if="selectedTemplate"
                class="rounded-4 border border-outline-gray-1 bg-surface-gray-1 p-2.5"
                data-testid="channel-whatsapp-template-preview"
              >
                <p class="text-xs font-medium text-ink-gray-6">
                  {{ __("Template preview") }}
                </p>
                <p
                  dir="auto"
                  class="mt-1 whitespace-pre-wrap text-p-sm text-ink-gray-9"
                >
                  {{ renderedPreview }}
                </p>
              </div>

              <p
                v-if="templateValidationError"
                class="text-xs text-ink-red-6"
                role="alert"
                data-testid="channel-whatsapp-template-error"
              >
                {{ templateValidationError }}
              </p>
            </template>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { WhatsAppIcon } from "@/components/icons";
import { __ } from "@/translation";
import {
  evaluateEligibility,
  findTemplateByKey,
  renderTemplatePreview,
  templateKey,
  validateTemplateParameters,
} from "@/utils/agentOutboundTicket.mjs";
import { Button, LoadingIndicator, frappeRequest } from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

export type OutboundChannel = "" | "Email" | "WhatsApp";

export interface ChannelPickerState {
  ready: boolean;
  loading: boolean;
  channel: OutboundChannel;
  eligibility: ReturnType<typeof evaluateEligibility>;
  whatsappMode: "text" | "template";
  selectedTemplate: {
    name: string;
    language: string;
    body: string;
    parameter_count: number;
  } | null;
  parameters: string[];
  canSubmit: boolean;
  blockingMessage: string | null;
  hideAttachments: boolean;
  descriptionOptional: boolean;
}

const props = defineProps<{
  contact: string;
  channel: OutboundChannel;
}>();

const emit = defineEmits<{
  "update:channel": [value: OutboundChannel];
  "update:state": [state: ChannelPickerState];
  "config-changed": [];
}>();

const loading = ref(false);
const loadError = ref("");
const rawEligibility = ref<Record<string, any> | null>(null);
const requestToken = ref(0);
const activeToken = ref(0);

const useTemplateInOpenWindow = ref(false);
const selectedTemplateKey = ref("");
const templateParameters = ref<string[]>([]);

const evaluated = computed(() =>
  evaluateEligibility({
    contact: props.contact,
    loading: loading.value,
    error: loadError.value || null,
    data: rawEligibility.value,
    requestToken: requestToken.value,
    activeToken: activeToken.value,
  })
);

const usingTemplate = computed(() => {
  if (props.channel !== "WhatsApp" || !evaluated.value.whatsapp.available) {
    return false;
  }
  return !evaluated.value.whatsapp.windowOpen || useTemplateInOpenWindow.value;
});

const selectedTemplate = computed(() =>
  findTemplateByKey(evaluated.value.whatsapp.templates, selectedTemplateKey.value)
);

const parameterCount = computed(() =>
  Number(selectedTemplate.value?.parameter_count || 0)
);

const renderedPreview = computed(() =>
  selectedTemplate.value
    ? renderTemplatePreview(selectedTemplate.value.body, templateParameters.value)
    : ""
);

const templateValidation = computed(() => {
  if (!usingTemplate.value) {
    return { valid: true, normalized: [], error: null };
  }
  return validateTemplateParameters(
    selectedTemplate.value,
    templateParameters.value.slice(0, parameterCount.value)
  );
});

const templateValidationError = computed(() =>
  usingTemplate.value && !templateValidation.value.valid
    ? templateValidation.value.error
    : null
);

function selectChannel(next: "Email" | "WhatsApp") {
  if (loading.value) return;
  if (props.channel !== next) {
    emit("update:channel", next);
    emit("config-changed");
  }
}

function resetTemplateSelection(templates: any[]) {
  useTemplateInOpenWindow.value = false;
  if (Array.isArray(templates) && templates.length > 0) {
    const first = templates[0];
    selectedTemplateKey.value = templateKey(first);
    templateParameters.value = Array.from(
      { length: Number(first.parameter_count || 0) },
      () => ""
    );
  } else {
    selectedTemplateKey.value = "";
    templateParameters.value = [];
  }
}

async function fetchEligibility() {
  const targetContact = (props.contact || "").trim();
  const token = ++activeToken.value;
  rawEligibility.value = null;
  loadError.value = "";
  resetTemplateSelection([]);

  if (!targetContact) {
    loading.value = false;
    requestToken.value = token;
    return;
  }

  loading.value = true;
  try {
    const result = await frappeRequest<Record<string, any>>({
      url: "helpdesk.api.contact.get_outbound_eligibility",
      method: "GET",
      params: { contact: targetContact },
    });
    if (token !== activeToken.value) return;
    requestToken.value = token;
    rawEligibility.value = result || null;
    resetTemplateSelection(result?.whatsapp?.templates || []);
  } catch (err: any) {
    if (token !== activeToken.value) return;
    requestToken.value = token;
    loadError.value =
      err?.messages?.[0] ||
      err?.message ||
      __("Could not check outbound channel availability.");
  } finally {
    if (token === activeToken.value) {
      loading.value = false;
    }
  }
}

watch(
  () => props.contact,
  () => {
    emit("update:channel", "");
    emit("config-changed");
    fetchEligibility();
  },
  { immediate: true }
);

watch(selectedTemplateKey, (key) => {
  const tpl = findTemplateByKey(evaluated.value.whatsapp.templates, key);
  const count = Number(tpl?.parameter_count || 0);
  templateParameters.value = Array.from({ length: count }, () => "");
  emit("config-changed");
});

watch(
  [useTemplateInOpenWindow, templateParameters],
  () => {
    emit("config-changed");
  },
  { deep: true }
);

const pickerState = computed<ChannelPickerState>(() => {
  const el = evaluated.value;
  let canSubmit = false;
  let blockingMessage: string | null = null;

  if (!props.contact) {
    blockingMessage = __("Choose a customer.");
  } else if (loading.value || !el.ready) {
    blockingMessage = loadError.value || __("Checking outbound availability…");
  } else if (!props.channel) {
    blockingMessage = __("Choose a channel (Email or WhatsApp).");
  } else if (props.channel === "Email") {
    canSubmit = el.email.available;
    blockingMessage = el.email.available ? null : el.email.message;
  } else if (props.channel === "WhatsApp") {
    if (!el.whatsapp.available) {
      blockingMessage = el.whatsapp.message;
    } else if (usingTemplate.value && !templateValidation.value.valid) {
      blockingMessage = templateValidation.value.error;
    } else {
      canSubmit = true;
    }
  }

  return {
    ready: el.ready,
    loading: loading.value,
    channel: props.channel,
    eligibility: el,
    whatsappMode: usingTemplate.value ? "template" : "text",
    selectedTemplate: selectedTemplate.value,
    parameters: templateParameters.value.slice(0, parameterCount.value),
    canSubmit,
    blockingMessage,
    hideAttachments: props.channel === "WhatsApp",
    descriptionOptional: props.channel === "WhatsApp" && usingTemplate.value,
  };
});

watch(
  pickerState,
  (state) => {
    emit("update:state", state);
  },
  { immediate: true, deep: true }
);
</script>
