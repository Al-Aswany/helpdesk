<template>
  <div class="flex flex-col overflow-y-auto">
    <LayoutHeader>
      <template #left-header>
        <Breadcrumbs :items="breadcrumbs" />
      </template>
      <template #right-header>
        <CustomActions v-if="customActions.length" :actions="customActions" />
      </template>
    </LayoutHeader>
    <div class="mx-auto flex w-full max-w-4xl flex-col gap-5 px-5 pt-6">
      <TicketContactPicker v-model="contact" />
      <TicketChannelPicker
        v-model:channel="channel"
        :contact="contact"
        @update:state="pickerState = $event"
        @config-changed="invalidateFrozenSubmit"
      />
      <div
        v-if="emailTimeoutNotice"
        class="flex items-start gap-2 rounded-4 bg-surface-amber-2 p-3 text-p-sm text-ink-amber-8"
        role="alert"
        data-testid="email-timeout-notice"
      >
        <LucideTriangleAlert
          class="mt-0.5 size-4 shrink-0"
          aria-hidden="true"
        />
        <div>
          <p>
            {{
              __(
                "We could not confirm whether the Email ticket was created. Check the Tickets list before retrying to avoid creating a duplicate ticket."
              )
            }}
          </p>
          <router-link
            class="mt-1 inline-block font-medium underline"
            :to="{ name: 'TicketsAgent' }"
          >
            {{ __("Open Tickets list") }}
          </router-link>
        </div>
      </div>
      <NewTicketForm
        :template="templateId || 'Default'"
        :initial-subject="String(route.query.subject ?? '')"
        :contact="contact"
        :outbound="outboundConfig"
        is-agent
        :date-format="dateFormat"
        :time-format="timeFormat"
        :dialog="$dialog"
        @actions="customActions = $event"
        @form-edited="invalidateFrozenSubmit"
        @created="openTicket"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { LayoutHeader } from "@/components";
// The portal's own; Studio only finds custom components under studio/.
import CustomActions from "../../../../studio/helpdesk/components/header/CustomActions.vue";
import NewTicketForm from "../../../../studio/helpdesk/components/ticket/NewTicketForm.vue";
import TicketChannelPicker, {
  type ChannelPickerState,
  type OutboundChannel,
} from "../../components/ticket/TicketChannelPicker.vue";
import TicketContactPicker from "../../components/ticket/TicketContactPicker.vue";
import { useAuthStore } from "@/stores/auth";
import { globalStore } from "@/stores/globalStore";
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import {
  buildAgentOutboundPayload,
  isIndeterminateSubmitError,
} from "@/utils/agentOutboundTicket.mjs";
import { useOnboarding } from "@framework/ui";
import { Breadcrumbs, usePageMeta } from "frappe-ui";
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

defineProps<{ templateId?: string }>();

const route = useRoute();
const router = useRouter();
const { updateOnboardingStep } = useOnboarding("helpdesk") ?? {};
const { isManager, userId: userID } = useAuthStore();
const contact = ref("");
const channel = ref<OutboundChannel>("");
const pickerState = ref<ChannelPickerState | null>(null);
const customActions = ref([]);
const { $dialog } = globalStore();
const dateFormat = window.date_format?.toUpperCase();
const timeFormat = window.time_format;

const activeRequestId = ref("");
const frozenPayload = ref<Record<string, any> | null>(null);
const emailTimeoutNotice = ref(false);

function invalidateFrozenSubmit() {
  frozenPayload.value = null;
  activeRequestId.value = "";
  emailTimeoutNotice.value = false;
}

const outboundConfig = computed(() => ({
  channel: channel.value,
  canSubmit: Boolean(pickerState.value?.canSubmit),
  blockingMessage: pickerState.value?.blockingMessage || null,
  hideAttachments: Boolean(pickerState.value?.hideAttachments),
  descriptionOptional: Boolean(pickerState.value?.descriptionOptional),
  preparePayload(formInput: {
    subject: string;
    description: string;
    template: string;
    formFields: Record<string, any>;
    attachments: any[];
  }) {
    if (frozenPayload.value) {
      return frozenPayload.value;
    }
    const requestId = activeRequestId.value || crypto.randomUUID();
    activeRequestId.value = requestId;
    const payload = buildAgentOutboundPayload({
      isAgent: true,
      contact: contact.value,
      channel: channel.value,
      subject: formInput.subject,
      description: formInput.description,
      template: formInput.template,
      formFields: formInput.formFields,
      attachments: formInput.attachments,
      eligibility: pickerState.value?.eligibility,
      whatsappMode: pickerState.value?.whatsappMode,
      whatsappTemplate: pickerState.value?.selectedTemplate,
      whatsappParameters: pickerState.value?.parameters,
      requestId,
    });
    frozenPayload.value = payload;
    return payload;
  },
  onSubmitOutcome(
    outcome: "success" | "rejected" | "indeterminate",
    error?: unknown
  ) {
    if (outcome === "success") {
      frozenPayload.value = null;
      activeRequestId.value = "";
      emailTimeoutNotice.value = false;
      return;
    }
    if (outcome === "rejected") {
      frozenPayload.value = null;
      activeRequestId.value = crypto.randomUUID();
      emailTimeoutNotice.value = false;
      return;
    }
    if (channel.value === "Email" && isIndeterminateSubmitError(error)) {
      emailTimeoutNotice.value = true;
    }
  },
}));

function openTicket(ticket: { name: string }) {
  router.push({ name: "TicketAgent", params: { ticketId: ticket.name } });
  if (isManager) {
    updateOnboardingStep?.("create_first_ticket", true, false, () =>
      localStorage.setItem("firstTicket", ticket.name)
    );
  }
}

const breadcrumbs = [
  { label: __("Tickets"), route: { name: "TicketsAgent" } },
  { label: __("New Ticket"), route: { name: "TicketAgentNew" } },
];

usePageMeta(() => ({ title: __("New Ticket") }));

onMounted(() => capture("new_ticket_page", { data: { user: userID } }));
</script>
