<script setup>
import { computed, nextTick, onScopeDispose, ref, watch } from "vue";
import { NAlert, NButton, NDatePicker, NForm, NFormItem, NInput, NModal, NSelect } from "naive-ui";

import { getBudgets, saveBudgets } from "../api/budgets";
import { getCategories } from "../api/categories";
import { AUTH_TOKEN_KEY, errorMessage } from "../api/http";
import {
  allocationBalance, amountCents, budgetConfiguration, decimalFromCents, inspectSave,
  monthInShanghai, sameConfiguration, shiftMonth,
} from "../budget-form";
import DeskFrame from "../components/DeskFrame.vue";
import { useLedgerAccess } from "../composables/useLedgerAccess";
import { useAuthStore } from "../stores/auth";

const month = ref(monthInShanghai());
const todayMonth = ref(month.value);
const result = ref(null);
const loading = ref(false);
const readError = ref("");
const notice = ref("");
const draft = ref(null);
const mode = ref("editing");
const formError = ref("");
const reloadError = ref("");
const saving = ref(false);
const checking = ref(false);
const confirmDiscard = ref(false);
const options = ref([]);
const optionsLoading = ref(false);
const optionsError = ref("");
const settingsButton = ref(null);
const continueButton = ref(null);
const cancelButton = ref(null);

const { forbidden, handleAccessError } = useLedgerAccess();
const ownerToken = useAuthStore().token;
const ownerHeaders = { Authorization: `Bearer ${ownerToken}` };
const statusLabels = {
  unset: "未设置预算",
  within_budget: "预算内",
  exhausted: "已用完",
  overspent: "已超支",
};
const conflictNotice = "该月预算已在别处更新。重新读取后，本次修改将被放弃";

let requestId = 0;
let nextRowId = 0;
let submitted = null;
let active = true;

function sameSession() {
  if (!active) return false;
  if (localStorage.getItem(AUTH_TOKEN_KEY) === ownerToken) return true;
  active = false;
  requestId += 1;
  draft.value = null;
  result.value = null;
  window.location.reload();
  return false;
}

function onStorage(event) {
  if (event.key === AUTH_TOKEN_KEY || event.key === null) sameSession();
}
window.addEventListener("storage", onStorage);
onScopeDispose(() => {
  active = false;
  requestId += 1;
  window.removeEventListener("storage", onStorage);
});

const previousMonth = computed(() => shiftMonth(month.value, -1));
const nextMonth = computed(() => shiftMonth(month.value, 1));
const rows = computed(() => [{ ...result.value.total, category_id: null, category_name: "总预算" }, ...result.value.categories]);
const changed = computed(() => draft.value && !sameConfiguration(draft.value, draft.value.initial));
const balance = computed(() => draft.value ? allocationBalance(draft.value.total, draft.value.categories) : null);
const totalError = computed(() => draft.value?.total === "" ? "请填写金额，或清空总预算。"
  : draft.value?.total != null ? amountError(draft.value.total) : "");
const allocationError = computed(() => {
  if (draft.value?.total === null && draft.value.categories.length) return "请设置总预算，或清空分类预算。";
  if (balance.value !== null && balance.value < 0n) {
    return `超出可分配额度 ${money(decimalFromCents(-balance.value))}`;
  }
  return "";
});
const busy = computed(() => saving.value || checking.value);
const editorLocked = computed(() => busy.value || mode.value !== "editing");
const canSave = computed(() => {
  if (!draft.value || editorLocked.value || !changed.value || totalError.value || allocationError.value) return false;
  return draft.value.categories.every((row) => row.category_id !== null && amountCents(row.amount) !== null && !categoryError(row));
});
const canAddCategory = computed(() => draft.value && !draft.value.categories.some((row) => row.category_id === null)
  && options.value.some(({ value }) => !draft.value.categories.some(({ category_id }) => category_id === value)));

function money(amount) {
  if (amount === null) return "—";
  const [whole, fraction] = amount.split(".");
  return `¥${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}.${fraction}`;
}

function amountError(amount) {
  return amountCents(amount) === null ? "请输入正数，整数最多十位，小数最多两位。" : "";
}

function monthLabel(value) {
  const [year, monthNumber] = value.split("-");
  return `${year} 年 ${Number(monthNumber)} 月`;
}

function monthDisabled(timestamp) {
  const year = new Date(timestamp).getFullYear();
  return year < 1000 || year > 9999;
}

function labelMonthPicker(picker) {
  picker?.$el.querySelector("input")?.setAttribute("aria-labelledby", "budget-month-label");
}

function changeMonth(value) {
  if (!draft.value && typeof value === "string" && /^[1-9][0-9]{3}-(0[1-9]|1[0-2])$/.test(value)) {
    month.value = value;
    todayMonth.value = monthInShanghai();
  }
}

async function readMonth() {
  if (!sameSession()) return;
  const id = ++requestId;
  const selected = month.value;
  result.value = null;
  loading.value = true;
  readError.value = "";
  notice.value = "";
  try {
    const data = await getBudgets(selected, ownerHeaders);
    if (id === requestId && sameSession()) result.value = data;
  } catch (error) {
    if (id === requestId && sameSession() && !handleAccessError(error)) readError.value = "无法加载该月预算。";
  } finally {
    if (id === requestId) loading.value = false;
  }
}
watch(month, readMonth, { immediate: true });

async function loadOptions() {
  if (!sameSession()) return;
  const editing = draft.value;
  optionsError.value = "";
  optionsLoading.value = true;
  try {
    const data = await getCategories({ headers: ownerHeaders });
    if (draft.value !== editing || !sameSession()) return;
    options.value = data.items.filter(({ type }) => type === "expense").map(({ id, name }) => ({ value: id, label: name }));
  } catch (error) {
    if (draft.value === editing && sameSession() && !handleAccessError(error)) optionsError.value = "无法加载支出分类。";
  } finally {
    if (draft.value === editing) optionsLoading.value = false;
  }
}

function openEditor() {
  if (!result.value || busy.value || !sameSession()) return;
  const initial = budgetConfiguration(result.value);
  draft.value = {
    month: result.value.month,
    version: result.value.version,
    initial,
    total: initial.total,
    categories: result.value.categories.map(({ category_id, category_name, amount }) =>
      ({ key: ++nextRowId, category_id, category_name, amount })),
  };
  mode.value = "editing";
  formError.value = "";
  reloadError.value = "";
  options.value = [];
  notice.value = "";
  loadOptions();
}

function optionsFor(row) {
  const values = options.value.map((option) => ({
    ...option,
    disabled: draft.value.categories.some((other) => other.key !== row.key && other.category_id === option.value),
  }));
  if (row.category_id !== null && !values.some(({ value }) => value === row.category_id)) {
    values.push({ value: row.category_id, label: row.category_name, disabled: true });
  }
  return values;
}

function categoryError(row) {
  if (!row.category_id || optionsLoading.value || optionsError.value) return "";
  return options.value.some(({ value }) => value === row.category_id) ? "" : "该分类已不可用，请移除或重新选择。";
}

function chooseCategory(row, value) {
  row.category_id = value;
  row.category_name = options.value.find((option) => option.value === value).label;
}

function closeEditor(message = "") {
  confirmDiscard.value = false;
  draft.value = null;
  submitted = null;
  notice.value = message;
}

function requestClose() {
  if (busy.value || !draft.value) return;
  if (confirmDiscard.value) {
    returnToEditor();
  } else if (changed.value) {
    confirmDiscard.value = true;
    nextTick(() => continueButton.value?.$el.focus());
  } else {
    closeEditor();
  }
}

function returnToEditor() {
  confirmDiscard.value = false;
  nextTick(() => cancelButton.value?.$el.focus());
}

function discardEditor() {
  const needsRefresh = mode.value !== "editing";
  closeEditor();
  if (needsRefresh) readMonth();
}

async function save() {
  if (!canSave.value || !sameSession()) return;

  const editing = draft.value;
  submitted = {
    version: editing.version,
    total: editing.total,
    categories: editing.categories.map(({ category_id, amount }) => ({ category_id, amount })),
  };
  formError.value = "";
  saving.value = true;
  try {
    const data = await saveBudgets(editing.month, submitted, ownerHeaders);
    if (draft.value !== editing || !sameSession()) return;
    result.value = data;
    closeEditor("预算已保存。");
  } catch (error) {
    if (draft.value !== editing || !sameSession() || handleAccessError(error)) return;
    const status = error.response?.status;
    const code = error.response?.data?.code;
    if (status === 409 && (code === "BUDGET_VERSION_CONFLICT" || code === "BUDGET_WRITE_CONFLICT")) {
      mode.value = "conflict";
    } else if (!status || status >= 500) {
      mode.value = "unknown";
    } else {
      formError.value = errorMessage(error, "暂时无法保存预算。");
      if (code === "CATEGORY_NOT_FOUND" || code === "CATEGORY_TYPE_MISMATCH") loadOptions();
    }
  } finally {
    saving.value = false;
  }
}

async function recheck() {
  if (busy.value || mode.value === "editing" || !draft.value || !sameSession()) return;

  const editing = draft.value;
  checking.value = true;
  reloadError.value = "";
  try {
    const latest = await getBudgets(editing.month, ownerHeaders);
    if (draft.value !== editing || !sameSession()) return;
    if (mode.value === "conflict") {
      result.value = latest;
      closeEditor();
      return;
    }

    const outcome = inspectSave(latest, submitted);
    if (outcome === "applied") {
      result.value = latest;
      closeEditor("当前预算与草稿一致");
    } else if (outcome === "retry") {
      result.value = latest;
      mode.value = "editing";
      formError.value = "当前仍是原来的预算设置，可以手动重试。";
    } else {
      mode.value = "conflict";
    }
  } catch (error) {
    if (draft.value === editing && sameSession() && !handleAccessError(error)) {
      reloadError.value = "无法重新读取该月预算，请重试。";
    }
  } finally {
    checking.value = false;
  }
}
</script>

<template>
  <DeskFrame ledger title="预算管理">
    <template #actions>
      <NButton v-if="!forbidden" ref="settingsButton" type="primary" :disabled="!result || !!draft" @click="openEditor">设置预算</NButton>
    </template>

    <NAlert v-if="forbidden" type="warning">
      仅普通用户可访问。<router-link :to="{ name: 'admin' }">前往管理页</router-link>
    </NAlert>
    <template v-else>
      <div class="month-controls" role="group" aria-label="预算月份">
        <span id="budget-month-label" class="month-label">月份</span>
        <NButton :disabled="!previousMonth || !!draft" @click="changeMonth(previousMonth)">上一月</NButton>
        <NDatePicker :ref="labelMonthPicker" class="month-picker" type="month" :formatted-value="month"
          value-format="yyyy-MM" format="yyyy 年 M 月" :is-date-disabled="monthDisabled" :disabled="!!draft"
          @update:formatted-value="changeMonth" />
        <NButton :disabled="!nextMonth || !!draft" @click="changeMonth(nextMonth)">下一月</NButton>
        <NButton v-if="month !== todayMonth" text type="primary" class="current-month" :disabled="!!draft"
          @click="changeMonth(monthInShanghai())">回到本月</NButton>
      </div>

      <p v-if="notice" class="notice" role="status">{{ notice }}</p>
      <p v-if="loading" class="state" role="status">正在加载该月预算…</p>
      <NAlert v-else-if="readError" type="error" role="alert" class="state">
        {{ readError }} <NButton text @click="readMonth">重新加载</NButton>
      </NAlert>
      <table v-else-if="result" class="budget-ledger" role="table" :aria-label="`${monthLabel(month)}预算执行`">
        <thead role="rowgroup">
          <tr role="row">
            <th scope="col" role="columnheader">预算项目</th>
            <th scope="col" role="columnheader">预算额</th>
            <th scope="col" role="columnheader">已用</th>
            <th scope="col" role="columnheader">剩余／超出</th>
            <th scope="col" role="columnheader">状态</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          <template v-for="(row, index) in rows" :key="row.category_id ?? 'total'">
            <tr v-if="index === 1" class="section-row" role="row">
              <td colspan="5" role="cell"><h2>分类预算</h2></td>
            </tr>
            <tr class="budget-row" :class="{ 'total-row': index === 0, overspent: row.status === 'overspent' }" role="row">
              <th scope="row" class="row-name" role="rowheader">{{ row.category_name }}</th>
              <td class="budget-amount number" role="cell"><span class="mobile-label">预算额</span>{{ money(row.amount) }}</td>
              <td class="spent number" role="cell"><span class="mobile-label">已用</span>{{ money(row.used) }}</td>
              <td class="balance number" role="cell">
                <template v-if="row.status === 'overspent'"><span class="balance-label">超出</span>{{ money(row.remaining.slice(1)) }}</template>
                <template v-else><span class="mobile-label">剩余</span>{{ money(row.remaining) }}</template>
              </td>
              <td class="row-status" role="cell">{{ statusLabels[row.status] }}</td>
            </tr>
          </template>
          <tr v-if="!result.categories.length" class="section-row" role="row">
            <td colspan="5" role="cell"><h2>分类预算</h2><p class="empty">未设置分类预算</p></td>
          </tr>
        </tbody>
      </table>

      <NModal :show="!!draft" to="#ledger-dialogs" preset="card" class="ledger-dialog"
        :style="{ '--ledger-dialog-width': confirmDiscard ? '400px' : '640px' }"
        :title="confirmDiscard ? '放弃本月的修改？' : draft ? `设置 ${monthLabel(draft.month)}预算` : '设置预算'"
        :aria-label="confirmDiscard ? '放弃本月的修改？' : '设置预算'" :closable="!busy && !confirmDiscard"
        :mask-closable="false" :close-on-esc="false" @update:show="requestClose" @mask-click="requestClose" @esc="requestClose"
        @after-leave="settingsButton?.$el.focus()">
        <div v-if="confirmDiscard">
          <p>{{ mode === "unknown" ? "本次保存结果待核对。退出编辑后将重新读取该月预算。" : "本月的修改还未保存。" }}</p>
          <div class="form-actions">
            <NButton ref="continueButton" type="primary" @click="returnToEditor">继续编辑</NButton>
            <NButton @click="discardEditor">放弃修改</NButton>
          </div>
        </div>
        <NForm v-else-if="draft" :disabled="editorLocked" :show-feedback="false" @submit.prevent="save">
            <div class="total-editor">
              <NFormItem label="总预算（元）" :label-props="{ for: 'budget-total' }"
                :validation-status="totalError ? 'error' : undefined">
                <NInput :value="draft.total ?? ''" placeholder="0.00"
                  :input-props="{ id: 'budget-total', inputmode: 'decimal', 'aria-invalid': !!totalError, 'aria-describedby': totalError ? 'total-error' : undefined }"
                  @update:value="draft.total = $event" />
              </NFormItem>
              <NButton v-if="draft.total !== null" text :disabled="editorLocked" @click="draft.total = null">清空总预算</NButton>
            </div>
            <p v-if="totalError" id="total-error" class="field-error">{{ totalError }}</p>
            <div class="allocation-heading">
              <h2>分类预算分配</h2>
              <div aria-live="polite">
                <span v-if="allocationError" class="field-error">{{ allocationError }}</span>
                <span v-else-if="balance !== null" class="available">还可分配 {{ money(decimalFromCents(balance)) }}</span>
              </div>
            </div>
            <div v-for="(row, index) in draft.categories" :key="row.key" class="allocation-row">
              <NSelect filterable :value="row.category_id" :options="optionsFor(row)" :loading="optionsLoading"
                :input-props="{ 'aria-label': `分类 ${index + 1}` }" placeholder="选择支出分类" :disabled="editorLocked || !!optionsError"
                @update:value="chooseCategory(row, $event)" />
              <NInput v-model:value="row.amount" placeholder="预算额（元）" :disabled="editorLocked"
                :input-props="{ inputmode: 'decimal', 'aria-label': `分类预算金额 ${index + 1}`,
                  'aria-describedby': `allocation-message-${row.key}`, 'aria-invalid': !!row.amount && !!amountError(row.amount) }" />
              <NButton text :disabled="editorLocked" :aria-label="`移除分类预算 ${index + 1}`"
                @click="draft.categories.splice(index, 1)">移除</NButton>
              <span v-if="categoryError(row) || (row.amount && amountError(row.amount))"
                :id="`allocation-message-${row.key}`" class="field-error line-error">
                {{ categoryError(row) || amountError(row.amount) }}
              </span>
            </div>
            <div class="allocation-actions">
              <NButton :disabled="editorLocked || optionsLoading || !!optionsError || !canAddCategory"
                @click="draft.categories.push({ key: ++nextRowId, category_id: null, category_name: '', amount: '' })">添加分类预算</NButton>
              <NButton v-if="draft.categories.length" text :disabled="editorLocked" @click="draft.categories = []">清空分类预算</NButton>
            </div>
            <p v-if="optionsError" class="field-error">
              {{ optionsError }} <NButton text :disabled="editorLocked" @click="loadOptions">重试</NButton>
            </p>
            <p v-if="changed && draft.total === null && !draft.categories.length" class="editor-note">保存后将清空本月全部预算。</p>
          <NAlert v-if="mode !== 'editing'" type="warning" role="alert" class="form-message">
            {{ mode === 'conflict' ? conflictNotice : "暂时无法确认是否保存。" }}
          </NAlert>
          <NAlert v-if="formError && mode === 'editing'" type="error" role="alert" class="form-message">{{ formError }}</NAlert>
          <NAlert v-if="reloadError" type="error" role="alert" class="form-message">{{ reloadError }}</NAlert>
          <div class="form-actions">
            <NButton ref="cancelButton" :disabled="busy" @click="requestClose">取消</NButton>
            <NButton v-if="mode !== 'editing'" :loading="checking" :disabled="checking" @click="recheck">
              {{ mode === "conflict" ? "重新读取" : "重新读取该月预算" }}
            </NButton>
            <NButton type="primary" attr-type="submit" :disabled="!canSave" :loading="saving">保存预算</NButton>
          </div>
        </NForm>
      </NModal>

    </template>
  </DeskFrame>
</template>

<style scoped>
.month-controls, .form-actions, .allocation-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.month-controls {
  margin-block-end: 24px;
  flex-wrap: wrap;
}

.month-label, .current-month {
  margin-inline-end: 4px;
}

.month-picker {
  width: 168px;
}

.notice, .state, .empty, .editor-note {
  color: var(--ledger-muted);
}

.budget-ledger {
  width: 100%;
  border-collapse: collapse;
  background: var(--ledger-panel);
}

.budget-ledger th, .budget-ledger td {
  padding: 12px 16px;
  border-bottom: 1px solid var(--ledger-rule);
  text-align: right;
}

.budget-ledger thead {
  color: var(--ledger-muted);
  font-size: 14px;
}

.budget-ledger th:first-child, .budget-ledger .section-row td {
  text-align: left;
}

.section-row h2, .allocation-heading h2 {
  margin: 0;
  font: 700 18px/1.5 var(--ledger-serif);
}

.row-name {
  width: 34%;
  overflow-wrap: anywhere;
  font-weight: 600;
}

.total-row .row-name {
  font: 700 20px/1.5 var(--ledger-serif);
}

.number, .available {
  font-variant-numeric: tabular-nums;
}

.mobile-label {
  display: none;
}

.balance-label {
  margin-inline-end: 4px;
}

.overspent .balance, .overspent .row-status, .field-error {
  color: var(--ledger-danger);
}

.empty {
  margin: 8px 0 0;
}

.total-editor, .allocation-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) max-content;
  gap: 8px 16px;
  align-items: end;
}

.total-editor > button {
  min-height: 34px;
}

.allocation-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-block: 24px 12px;
  padding-block-start: 12px;
  border-top: 1px solid var(--ledger-rule);
}

.allocation-row {
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr) max-content;
  margin-block-end: 8px;
  align-items: center;
}

.line-error {
  grid-column: 1 / -1;
}

.field-error, .editor-note {
  margin-block: 4px;
  font-size: 14px;
}

.allocation-actions {
  flex-wrap: wrap;
}

.form-actions {
  justify-content: flex-end;
  margin-block-start: 20px;
  flex-wrap: wrap;
}

.form-message {
  margin-block-start: 12px;
}

@media (max-width: 720px) {
  .month-controls {
    display: grid;
    grid-template-columns: auto minmax(0, 168px) auto;
    justify-content: start;
    margin-block-end: 16px;
  }

  .month-label, .current-month {
    grid-column: 1 / -1;
    justify-self: start;
  }

  .month-picker {
    width: auto;
    min-width: 0;
  }

  .budget-ledger thead {
    position: absolute;
    clip-path: inset(50%);
    width: 1px;
    height: 1px;
    overflow: hidden;
  }

  .budget-ledger .budget-row {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    border-bottom: 1px solid var(--ledger-rule);
    padding: 8px 12px;
    gap: 4px 8px;
  }

  .budget-ledger .budget-row > * {
    width: auto;
    padding: 0;
    border: 0;
    overflow-wrap: anywhere;
  }

  .row-name { grid-area: 1 / 1; }
  .row-status { grid-area: 1 / 2; }
  .budget-ledger .number { text-align: left; }
  .budget-ledger .spent { text-align: right; }
  .budget-ledger .balance { grid-column: 1 / -1; text-align: right; }
  .mobile-label {
    display: inline;
    margin-inline-end: 4px;
    color: var(--ledger-muted);
  }

  .budget-ledger .section-row td {
    padding-inline: 12px;
  }

  .allocation-heading {
    display: grid;
  }

  .allocation-row {
    grid-template-columns: minmax(0, 1fr) max-content;
    padding-block-end: 8px;
    border-bottom: 1px solid var(--ledger-rule);
  }

  .allocation-row > :first-child {
    grid-column: 1 / -1;
  }
}
</style>
