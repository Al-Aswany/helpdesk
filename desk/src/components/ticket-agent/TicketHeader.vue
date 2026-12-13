<template>
  <LayoutHeader>
    <template #left-header>
      <div class="flex min-w-0 max-w-[60%] items-center gap-1.5">
        <ChannelIcon
          v-if="channel.descriptor.value"
          :name="channel.descriptor.value.icon"
          :label="channel.descriptor.value.label"
          class="size-4 shrink-0 text-ink-gray-6"
        />
        <div class="flex min-w-0 flex-col truncate">
        <Breadcrumbs :items="breadcrumbs" class="breadcrumbs -ms-0.5">
          <template #prefix="{ item }">
            <Icon
              v-if="item.icon"
              :icon="item.icon"
              class="me-1 h-4 flex items-center justify-center self-center"
            />
          </template>
        </Breadcrumbs>
        </div>
      </div>
    </template>
    <template #right-header>
      <div class="flex gap-2 items-center">
        <MultipleAvatar
          :avatars="JSON.stringify(viewers)"
          size="md"
          :hide-name="true"
        />
        <!-- Custom Actions -->
        <div v-if="normalActions.length" class="flex gap-2">
          <Button v-for="action in normalActions" v-bind="action">
            <template v-if="action.icon" #prefix>
              <Icon :icon="action.icon" class="h-4 w-4" />
            </template>
          </Button>
        </div>
        <div v-if="groupedWithLabelActions.length">
          <div v-for="g in groupedWithLabelActions" :key="g.label">
            <Dropdown v-slot="{ open }" :options="g.action">
              <Button :label="__(g.label)">
                <template #suffix>
                  <component
                    :is="open ? LucideChevronUp : LucideChevronDown"
                    class="h-4"
                  />
                </template>
              </Button>
            </Dropdown>
          </div>
        </div>
        <!-- Status -->
        <Dropdown :options="statusDropdown" align="end">
          <template #default="{ open }">
            <Button :label="__(ticket.doc.status)" ref="statusRef">
              <template #prefix>
                <IndicatorIcon
                  :class="
                    ticketStatusStore.getStatus(ticket.doc.status)?.parsed_color
                  "
                />
              </template>
            </Button>
          </template>
        </Dropdown>
        <!-- Core Actions + Custom Actions -->
        <Dropdown
          v-if="groupedActions.length"
          :options="groupedActions"
          align="end"
        >
          <Button
            icon="lucide-more-horizontal"
            :aria-label="__('More actions')"
          />
        </Dropdown>
      </div>
    </template>
  </LayoutHeader>
  <TicketMergeModal
    :ticket="ticket.doc"
    v-if="showMergeModal"
    v-model="showMergeModal"
    @update="ticket.reload()"
  />
  <TicketSubjectModal v-model="showSubjectDialog" />
  <Dialog
    v-model:open="showDeleteDialog"
    :title="__('Delete ticket #{0}', [ticket?.doc?.name ?? ''])"
    size="md"
    data-testid="delete-ticket-dialog"
  >
    <template #default>
      <p class="text-p-base text-ink-gray-7">
        {{
          __(
            "Are you sure you want to delete this ticket? This is an irreversible action and cannot be undone."
          )
        }}
      </p>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button
          variant="subtle"
          :label="__('Cancel')"
          :disabled="isDeleting"
          @click="showDeleteDialog = false"
        />
        <Button
          variant="solid"
          theme="red"
          icon-left="lucide-trash-2"
          :label="__('Delete')"
          :loading="isDeleting"
          data-testid="confirm-delete-ticket"
          @click="confirmDeleteTicket"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import LucideMerge from "~icons/lucide/merge";
import LucidePhone from "~icons/lucide/phone";
import LucideChevronUp from "~icons/lucide/chevron-up";
import LucideChevronDown from "~icons/lucide/chevron-down";
import Icon from "@helpdesk/shared/Icon.vue";
import { MultipleAvatar } from "@/components";
import ChannelIcon from "@/components/channel/ChannelIcon.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import TicketMergeModal from "@/components/ticket/TicketMergeModal.vue";
import { showMergeModal } from "@/pages/ticket/modalStates";
import { setupCustomizations } from "@helpdesk/shared/formScripts";
import { useNotifyTicketUpdate } from "@/composables/realtime";
import { useTicketChannel } from "@/composables/ticketChannel";
import { reloadTicketFeed } from "@/composables/useTicket";
import { useShortcut } from "@helpdesk/shared/shortcuts";
import { useView } from "@/composables/useView";
import { useAuthStore } from "@/stores/auth";
import { globalStore } from "@/stores/globalStore";
import { useTicketStatusStore } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import { CustomizationSymbol, TicketSymbol, View } from "@/types";
import { HDTicketStatus } from "@/types/doctypes";
import { getIcon } from "@/utils";
import {
  canDeleteTickets,
  extractDeleteErrorMessage,
} from "@/utils/ticketDelete";
import {
  Breadcrumbs,
  Button,
  call,
  createResource,
  Dialog,
  Dropdown,
  toast,
} from "frappe-ui";
import { storeToRefs } from "pinia";
import {
  computed,
  ComputedRef,
  h,
  inject,
  onMounted,
  PropType,
  ref,
  useTemplateRef,
  watchEffect,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import { IndicatorIcon } from "../icons";
import TicketSubjectModal from "./TicketSubjectModal.vue";
const { isAdmin, isManager } = storeToRefs(useAuthStore());
const canDelete = computed(() =>
  canDeleteTickets({ isAdmin: isAdmin.value, isManager: isManager.value })
);
const showDeleteDialog = ref(false);
const isDeleting = ref(false);

defineProps({
  viewers: {
    type: Array as PropType<string[]>,
    required: true,
  },
});

const route = useRoute();
const router = useRouter();
const { findView } = useView("HD Ticket");
const ticketStatusStore = useTicketStatusStore();

const ticket = inject(TicketSymbol)!;
const channel = useTicketChannel(() => ticket.value?.doc?.name);
const customizations = inject(CustomizationSymbol)!;
const showSubjectDialog = ref(false);

const { notifyTicketUpdate } = useNotifyTicketUpdate(ticket.value?.name);
const statusDropdown = computed(() => {
  const statuses =
    ticketStatusStore.statuses.data?.filter((s) => s.enabled) || [];
  return statuses.map((o: HDTicketStatus) => ({
    label: __(o.label_agent),
    value: o.label_agent,
    onClick: () => {
      notifyTicketUpdate("Status", o.label_agent);
      if (ticket.value.doc.status === o.label_agent) return;
      ticket.value.setValue.submit(
        { status: o.label_agent },
        { onSuccess: () => reloadTicketFeed(ticket.value.name) }
      );
    },
    icon: () =>
      h(IndicatorIcon, {
        class: o.parsed_color,
      }),
  }));
});
const breadcrumbs = computed(() => {
  let items = [{ label: __("Tickets"), route: { name: "TicketsAgent" } }];
  if (route.query.view) {
    const currView: ComputedRef<View> = findView(route.query.view as string);
    if (currView) {
      items.push({
        label: __(currView.value?.label),
        icon: getIcon(currView.value?.icon),
        route: { name: "TicketsAgent", query: { view: currView.value?.name } },
      });
    }
  }
  items.push({
    label: ticket.value.doc?.subject,
    onClick: () => {
      showSubjectDialog.value = true;
    },
  });
  return items;
});

function updateField(fieldname: string, value: string, callback = () => {}) {
  const doc = ticket.value;
  doc.setValue.submit({
    [fieldname]: value,
  });
  callback();
}

function handleDeleteTicket() {
  if (!canDelete.value) return;
  showDeleteDialog.value = true;
}

async function confirmDeleteTicket() {
  const ticketName = ticket?.value?.doc?.name;
  if (!ticketName || isDeleting.value) return;
  isDeleting.value = true;
  try {
    await call("helpdesk.api.ticket.delete_ticket", {
      name: ticketName,
    });
    showDeleteDialog.value = false;
    toast.success(__("Ticket deleted successfully."));
    await router.push({ name: "TicketsAgent" });
  } catch (err: unknown) {
    toast.error(
      extractDeleteErrorMessage(err, __("Failed to delete ticket."))
    );
  } finally {
    isDeleting.value = false;
  }
}

const ticketCount = createResource({
  url: "frappe.client.get_count",
  makeParams: () => ({
    doctype: "HD Ticket",
    filters: {
      status_category: ["!=", "Resolved"],
      is_merged: 0,
    },
  }),
  auto: true,
});
const showMergeOption = computed(() => {
  return (
    !ticket?.value?.doc?.is_merged &&
    ["Open", "Paused"].includes(ticket?.value?.doc?.status_category) &&
    ticketCount.data > 1
  );
});
const defaultActions = computed(() => {
  const items = [
    {
      label: __("Schedule callback"),
      icon: LucidePhone,
      condition: () => !!ticket.value.doc?.name,
      onClick: () =>
        router.push({
          name: "FollowUp",
          query: { ticket: ticket.value.doc.name },
        }),
    },
  ];

  if (showMergeOption.value) {
    items.push({
      label: __("Merge Ticket"),
      icon: LucideMerge,
      condition: () => !ticket.value.doc.is_merged,
      onClick: () => (showMergeModal.value = true),
    });
  }

  return [
    {
      group: __("Default actions"),
      hideLabel: true,
      options: items,
    },
  ];
});

const deleteAction = computed(() => {
  if (!canDelete.value) return [];
  return [
    {
      group: __("Default actions"),
      hideLabel: true,
      options: [
        {
          label: __("Delete Ticket"),
          icon: "lucide-trash-2",
          theme: "red",
          onClick: handleDeleteTicket,
        },
      ],
    },
  ];
});

const actions = ref<any[]>([]);
const normalActions = computed(() => {
  return actions.value.filter((action) => !action.group);
});

const groupedWithLabelActions = computed(() => {
  let _actions = [];

  actions.value
    .filter((action) => action.buttonLabel && action.group)
    .forEach((action) => {
      let groupIndex = _actions.findIndex(
        (a) => a.label === action.buttonLabel
      );
      if (groupIndex > -1) {
        _actions[groupIndex].action.push(action);
      } else {
        _actions.push({
          label: __(action.buttonLabel),
          action: [action],
        });
      }
    });
  return _actions;
});

const groupedActions = computed(() => {
  let _actions = [];
  _actions = _actions.concat(defaultActions.value);
  _actions = _actions.concat(
    actions.value.filter((action) => action.group && !__(action.buttonLabel))
  );
  _actions = _actions.concat(deleteAction.value);
  // Drop empty groups so the kebab hides when there is nothing to show. Form
  // script actions are flat rows with no `options`, so they must survive.
  return _actions.filter((action) => !action.options || action.options.length);
});

const customizationCtx = computed(() => ({
  doc: ticket?.value?.doc,
  call,
  router,
  $dialog: globalStore().$dialog,
  updateField,
}));

// to manage the correct  customization context for actions, happens because of navigation between tickets using buttons
watchEffect(async () => {
  if (customizations.value?.data) {
    await setupCustomizations(
      customizations.value.data,
      customizationCtx.value
    );

    actions.value = [...(customizations.value?.data?._customActions || [])];
  }
});

const statusRef = useTemplateRef("statusRef");

onMounted(() => {
  useShortcut("s", () => {
    statusRef.value?.$el?.click();
  });
});
</script>

<style>
.breadcrumbs button {
  background-color: inherit !important;
  &:hover,
  &:focus {
    background-color: inherit !important;
  }
}
</style>
