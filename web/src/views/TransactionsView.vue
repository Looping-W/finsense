<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { NAlert, NButton, NDatePicker, NForm, NFormItem, NInput, NModal, NPagination, NRadioButton, NRadioGroup, NSelect } from "naive-ui";

import { getCategories } from "../api/categories";
import { errorMessage } from "../api/http";
import { createTransaction, deleteTransaction, getTransactions, updateTransaction } from "../api/transactions";
import DeskFrame from "../components/DeskFrame.vue";
import { useLedgerAccess } from "../composables/useLedgerAccess";

const types = [{ label: "支出", value: "expense" }, { label: "收入", value: "income" }];
const typeName = (type) => type === "expense" ? "支出" : "收入";
const shanghaiDate = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
});
const today = () => shanghaiDate.format(new Date());
const route = useRoute();
const { forbidden, handleAccessError } = useLedgerAccess();
const initialCategory = Number(route.query.category_id);
const filters = reactive({
  start_date: null,
  end_date: null,
  type: types.some(({ value }) => route.query.type === value) ? route.query.type : null,
  category_id: Number.isSafeInteger(initialCategory) && initialCategory > 0 ? initialCategory : null,
});
const page = ref(1);
const pageSize = 20;
const total = ref(0);
const rows = ref([]);
const categories = ref([]);
const listing = ref(true);
const categoriesLoading = ref(true);
const categoriesError = ref("");
const listError = ref("");
const filterError = ref("");
const notice = ref("");
const filtered = computed(() => Object.values(filters).some(Boolean));
let listRequest = 0;
let categoryRequest = 0;

const showForm = ref(false);
const editing = ref(null);
const form = reactive({ type: "expense", category_id: null, amount: "", trade_date: "", note: "" });
const fieldErrors = ref({});
const formError = ref("");
const saving = ref(false);
const unknown = ref(false);
const reviewing = ref(false);
const addButton = ref(null);
const resumeButton = ref(null);
const target = ref(null);
const showDelete = ref(false);
const deleteError = ref("");
const deleting = ref(false);
let formTrigger;
let deleteTrigger;

function optionsFor(type) {
  return categories.value.filter((category) => category.type === type)
    .map(({ id, name }) => ({ value: id, label: name }));
}

const formOptions = computed(() => optionsFor(form.type));
const filterOptions = computed(() => filters.type ? optionsFor(filters.type) : types.map(({ label, value }) => ({
  type: "group", label, key: value, children: optionsFor(value),
})));

async function loadCategories() {
  const request = ++categoryRequest;
  categoriesLoading.value = true;
  categoriesError.value = "";
  try {
    const { items } = await getCategories();
    if (request === categoryRequest) categories.value = items;
  } catch (error) {
    if (request === categoryRequest && !handleAccessError(error)) {
      categoriesError.value = "暂时无法加载分类。";
    }
  } finally {
    if (request === categoryRequest) categoriesLoading.value = false;
  }
}

async function loadList() {
  const request = ++listRequest;
  listError.value = "";
  filterError.value = "";
  if (filters.start_date && filters.end_date && filters.start_date > filters.end_date) {
    listing.value = false;
    filterError.value = "开始日期不能晚于结束日期。";
    return;
  }
  listing.value = true;
  try {
    const data = await getTransactions({ ...filters, page: page.value, page_size: pageSize });
    if (request !== listRequest) return;
    const lastPage = Math.max(1, Math.ceil(data.total / data.page_size));
    if (page.value > lastPage) {
      page.value = lastPage;
      return loadList();
    }
    rows.value = data.items;
    total.value = data.total;
  } catch (error) {
    if (request !== listRequest || handleAccessError(error)) return;
    if (filters.category_id && error?.response?.data?.code === "CATEGORY_NOT_FOUND") {
      notice.value = "筛选中的分类已不可用，已清除该分类。";
      filters.category_id = null;
      page.value = 1;
      loadCategories();
      return loadList();
    }
    if (error?.response?.status === 400) filterError.value = errorMessage(error, "请检查筛选条件。");
    else listError.value = "暂时无法加载账目。";
  } finally {
    if (request === listRequest) listing.value = false;
  }
}

function changeFilter(field, value) {
  filters[field] = value;
  if (field === "type" && value && !optionsFor(value).some((option) => option.value === filters.category_id)) {
    filters.category_id = null;
  }
  notice.value = "";
  page.value = 1;
  loadList();
}

function clearFilters() {
  Object.assign(filters, { start_date: null, end_date: null, type: null, category_id: null });
  notice.value = "";
  page.value = 1;
  loadList();
}

function changePage(value) {
  page.value = value;
  loadList();
}

function transactionFields(row) {
  return { type: row.type, category_id: row.category_id, amount: row.amount, trade_date: row.trade_date, note: row.note || null };
}

const draft = computed(() => transactionFields(form));
const changes = computed(() => {
  if (!editing.value) return draft.value;
  const before = transactionFields(editing.value);
  return Object.fromEntries(Object.entries(draft.value).filter(([field, value]) => before[field] !== value));
});

function openForm(row, event) {
  formTrigger = event.currentTarget;
  editing.value = row;
  Object.assign(form, row ? { ...transactionFields(row), note: row.note ?? "" } : {
    type: "expense", category_id: null, amount: "", trade_date: today(), note: "",
  });
  fieldErrors.value = {};
  formError.value = "";
  unknown.value = false;
  showForm.value = true;
}

function changeFormType(type) {
  form.type = type;
  if (!formOptions.value.some((option) => option.value === form.category_id)) form.category_id = null;
  fieldErrors.value.category_id = "";
}

function dateDisabled(timestamp) {
  const date = new Date(timestamp);
  const day = [String(date.getFullYear()).padStart(4, "0"), String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0")].join("-");
  return day < "1000-01-01" || day > today();
}

function validateForm() {
  const errors = {};
  if (!formOptions.value.some((option) => option.value === form.category_id)) errors.category_id = "请选择分类。";
  if (!/^[0-9]{1,10}(\.[0-9]{1,2})?$/.test(form.amount) || !/[1-9]/.test(form.amount)) {
    errors.amount = "请输入 0.01 到 9999999999.99 元的金额，最多两位小数。";
  }
  if (!form.trade_date || form.trade_date < "1000-01-01" || form.trade_date > today()) {
    errors.trade_date = "请选择今天或过去的交易日期。";
  }
  if (Array.from(form.note).length > 200) errors.note = "备注最多 200 个字符。";
  fieldErrors.value = errors;
  return Object.keys(errors).length === 0;
}

function rowMatches(row) {
  return (!filters.start_date || row.trade_date >= filters.start_date)
    && (!filters.end_date || row.trade_date <= filters.end_date)
    && (!filters.type || row.type === filters.type)
    && (!filters.category_id || row.category_id === filters.category_id);
}

async function save() {
  if (saving.value || unknown.value || categoriesLoading.value || categoriesError.value) return;
  formError.value = "";
  if (!validateForm()) return;
  saving.value = true;
  const existing = editing.value;
  try {
    const row = existing
      ? await updateTransaction(existing.id, changes.value)
      : await createTransaction(draft.value);
    showForm.value = false;
    notice.value = rowMatches(row) ? "账目已保存。" : "账目已保存。清除筛选后可查看。";
    if (!existing) page.value = 1;
    await loadList();
  } catch (error) {
    if (handleAccessError(error)) return;
    const code = error?.response?.data?.code;
    if (!existing && (!error.response || error.response.status === 504)) {
      unknown.value = true;
      formError.value = "暂时无法确认是否保存，请先刷新列表核对，再决定是否重试。";
    } else if (code === "CATEGORY_TYPE_MISMATCH") {
      fieldErrors.value.category_id = errorMessage(error, "分类与收支类型不匹配");
    } else if (code === "CATEGORY_NOT_FOUND") {
      form.category_id = null;
      fieldErrors.value.category_id = "该分类已不可用，请重新选择。";
      loadCategories();
    } else if (code === "TRANSACTION_NOT_FOUND") {
      showForm.value = false;
      notice.value = "这笔账目已不可用。";
      loadList();
    } else {
      formError.value = error?.response?.status === 400 ? errorMessage(error, "请检查表单内容。") : "暂时无法保存账目。";
    }
  } finally {
    saving.value = false;
  }
}

function checkSaved() {
  reviewing.value = true;
  showForm.value = false;
  loadList();
}

function resumeDraft() {
  reviewing.value = false;
  unknown.value = false;
  formError.value = "";
  showForm.value = true;
}

function restoreFocus(trigger, fallback) {
  if (trigger?.isConnected) trigger.focus();
  if (!trigger || document.activeElement !== trigger) fallback?.$el.focus();
}

function formClosed() {
  if (reviewing.value) resumeButton.value?.$el.focus();
  else restoreFocus(formTrigger, addButton.value);
}

function confirmDelete(row, event) {
  deleteTrigger = event.currentTarget;
  target.value = row;
  deleteError.value = "";
  showDelete.value = true;
}

async function remove() {
  if (deleting.value) return;
  deleting.value = true;
  deleteError.value = "";
  try {
    await deleteTransaction(target.value.id);
    showDelete.value = false;
    notice.value = "账目已删除。";
    await loadList();
  } catch (error) {
    if (handleAccessError(error)) return;
    if (error?.response?.data?.code === "TRANSACTION_NOT_FOUND") {
      showDelete.value = false;
      notice.value = "这笔账目已不可用。";
      loadList();
    } else {
      deleteError.value = "暂时无法删除账目。";
    }
  } finally {
    deleting.value = false;
  }
}

function money(row) {
  const amount = row.amount.replace(/\B(?=(\d{3})+\.)/g, ",");
  return `${row.type === "expense" ? "−" : "+"}¥${amount}`;
}

onMounted(() => {
  loadCategories();
  loadList();
});
</script>

<template>
  <DeskFrame title="收支记录" ledger>
    <template #actions>
      <NButton v-if="!forbidden" ref="addButton" type="primary" :disabled="reviewing" @click="openForm(null, $event)">记一笔</NButton>
    </template>

    <NAlert v-if="forbidden" type="warning" title="仅普通用户可访问">
      <router-link :to="{ name: 'admin' }">返回管理页</router-link>
    </NAlert>
    <template v-else>
      <div class="ledger-filters" aria-label="账目筛选" role="group">
        <div class="filter-field">
          <span id="start-date-label">开始日期</span>
          <NDatePicker aria-labelledby="start-date-label" :formatted-value="filters.start_date" value-format="yyyy-MM-dd"
            placeholder="选择开始日期" clearable @update:formatted-value="changeFilter('start_date', $event)" />
        </div>
        <div class="filter-field">
          <span id="end-date-label">结束日期</span>
          <NDatePicker aria-labelledby="end-date-label" :formatted-value="filters.end_date" value-format="yyyy-MM-dd"
            placeholder="选择结束日期" clearable @update:formatted-value="changeFilter('end_date', $event)" />
        </div>
        <div class="filter-field">
          <span id="filter-type-label">收支类型</span>
          <NSelect aria-labelledby="filter-type-label" :value="filters.type" :options="types" placeholder="全部类型"
            clearable @update:value="changeFilter('type', $event)" />
        </div>
        <div class="filter-field">
          <span id="filter-category-label">分类</span>
          <NSelect aria-labelledby="filter-category-label" :value="filters.category_id" :options="filterOptions"
            :loading="categoriesLoading" :disabled="!!categoriesError" placeholder="全部分类" clearable
            @update:value="changeFilter('category_id', $event)" />
        </div>
        <NButton :disabled="!filtered" @click="clearFilters">清除筛选</NButton>
      </div>
      <NAlert v-if="filterError" type="error" class="ledger-notice" role="alert">{{ filterError }}</NAlert>
      <NAlert v-if="categoriesError" type="warning" class="ledger-notice">
        {{ categoriesError }} <NButton text @click="loadCategories">刷新分类</NButton>
      </NAlert>
      <p v-if="notice" class="ledger-notice" role="status">{{ notice }}</p>
      <NAlert v-if="reviewing" type="warning" class="ledger-notice" title="请先核对是否已保存">
        可按交易日期筛选查找这笔账。核对后可以返回草稿，或在账目已保存时丢弃草稿。
        <div class="ledger-actions">
          <NButton ref="resumeButton" :disabled="listing || !!listError || !!filterError" @click="resumeDraft">返回草稿</NButton>
          <NButton text @click="reviewing = false">丢弃草稿</NButton>
        </div>
      </NAlert>

      <section v-if="!filterError" class="ledger-list" aria-label="账目列表" :aria-busy="listing">
        <p v-if="listing && !rows.length" class="ledger-state" role="status">正在加载账目</p>
        <NAlert v-else-if="listError" type="error" class="ledger-notice">
          {{ listError }} <NButton text @click="loadList">重新加载</NButton>
        </NAlert>
        <div v-else-if="!rows.length" class="ledger-state">
          <p>{{ filtered ? '没有符合筛选的记录' : '还没有收支记录' }}</p>
          <NButton v-if="filtered" @click="clearFilters">清除筛选</NButton>
          <NButton v-else-if="!reviewing" @click="openForm(null, $event)">记一笔</NButton>
        </div>
        <template v-else>
          <p v-if="listing" class="ledger-notice" role="status">正在更新账目</p>
          <table class="records" aria-label="收支记录" role="table">
            <thead><tr><th scope="col">日期</th><th scope="col">类型</th><th scope="col">分类</th>
              <th scope="col">备注</th><th scope="col" class="money">金额</th><th scope="col">操作</th></tr></thead>
            <tbody role="rowgroup">
              <tr v-for="row in rows" :key="row.id" role="row">
                <td class="record-date" role="cell">{{ row.trade_date }}</td>
                <td class="record-type" role="cell">{{ typeName(row.type) }}</td>
                <td class="record-category" role="cell">{{ row.category_name }}</td>
                <td class="record-note" role="cell"><span v-if="row.note">{{ row.note }}</span><span v-else class="no-note">—</span></td>
                <td class="money record-amount" :class="row.type" role="cell">{{ money(row) }}</td>
                <td class="record-actions" role="cell">
                  <NButton text :disabled="reviewing" @click="openForm(row, $event)">编辑</NButton>
                  <NButton text type="error" :disabled="reviewing" @click="confirmDelete(row, $event)">删除</NButton>
                </td>
              </tr>
            </tbody>
          </table>
          <div class="ledger-pagination">
            <span>共 {{ total }} 条</span>
            <NPagination class="desktop-pagination" :page="page" :page-size="pageSize" :item-count="total" @update:page="changePage" />
            <NPagination class="mobile-pagination" simple :page="page" :page-size="pageSize" :item-count="total" @update:page="changePage" />
          </div>
        </template>
      </section>

      <NModal v-model:show="showForm" to="#ledger-dialogs" preset="card" class="ledger-dialog"
        :title="editing ? '编辑账目' : '记一笔'" :aria-label="editing ? '编辑账目' : '记一笔'" :closable="!saving && !unknown"
        :mask-closable="false" :close-on-esc="!saving && !unknown" @after-leave="formClosed">
        <NForm :disabled="saving || unknown" @submit.prevent="save">
          <NFormItem label="收支类型">
            <NRadioGroup :value="form.type" name="transaction-type" @update:value="changeFormType">
              <NRadioButton v-for="type in types" :key="type.value" :value="type.value">{{ type.label }}</NRadioButton>
            </NRadioGroup>
          </NFormItem>
          <NFormItem label="分类" :feedback="fieldErrors.category_id" :validation-status="fieldErrors.category_id ? 'error' : undefined">
            <div class="category-picker">
              <NSelect v-model:value="form.category_id" aria-label="分类" placeholder="选择分类" :options="formOptions"
                :loading="categoriesLoading" :disabled="!!categoriesError || unknown" />
              <div class="category-links">
                <router-link :to="{ name: 'categories' }" target="_blank" rel="noopener">管理分类（新标签页）</router-link>
                <NButton text @click="loadCategories">刷新分类</NButton>
              </div>
              <span v-if="categoriesError || (!categoriesLoading && !formOptions.length)" class="helper-text">
                {{ categoriesError || '当前类型没有可选分类。' }}
              </span>
            </div>
          </NFormItem>
          <NFormItem label="金额（元）" :label-props="{ for: 'transaction-amount' }" :validation-status="fieldErrors.amount ? 'error' : undefined">
            <NInput v-model:value="form.amount" :input-props="{ id: 'transaction-amount', inputmode: 'decimal',
              'aria-invalid': !!fieldErrors.amount, 'aria-describedby': fieldErrors.amount ? 'transaction-amount-error' : undefined }" placeholder="0.00" />
            <template v-if="fieldErrors.amount" #feedback><span id="transaction-amount-error" role="alert">{{ fieldErrors.amount }}</span></template>
          </NFormItem>
          <NFormItem label="交易日期" :feedback="fieldErrors.trade_date" :validation-status="fieldErrors.trade_date ? 'error' : undefined">
            <NDatePicker v-model:formatted-value="form.trade_date" aria-label="交易日期" value-format="yyyy-MM-dd" :is-date-disabled="dateDisabled" />
          </NFormItem>
          <NFormItem label="备注（选填）" :label-props="{ for: 'transaction-note' }" :feedback="fieldErrors.note" :validation-status="fieldErrors.note ? 'error' : undefined">
            <NInput v-model:value="form.note" :input-props="{ id: 'transaction-note' }" type="textarea" :autosize="{ minRows: 2, maxRows: 4 }" />
          </NFormItem>
          <NAlert v-if="formError" :type="unknown ? 'warning' : 'error'" role="alert">{{ formError }}</NAlert>
          <div class="ledger-actions">
            <NButton v-if="unknown" type="primary" @click="checkSaved">刷新列表核对</NButton>
            <template v-else>
              <NButton :disabled="saving" @click="showForm = false">取消</NButton>
              <NButton attr-type="submit" type="primary" :loading="saving"
                :disabled="saving || categoriesLoading || !!categoriesError || (editing && !Object.keys(changes).length)">保存账目</NButton>
            </template>
          </div>
        </NForm>
      </NModal>

      <NModal v-model:show="showDelete" to="#ledger-dialogs" preset="card" class="ledger-dialog"
        title="删除账目" aria-label="删除账目" :closable="!deleting" :mask-closable="false" :close-on-esc="!deleting"
        @after-leave="restoreFocus(deleteTrigger, addButton)">
        <p v-if="target">删除 {{ target.trade_date }} 的「{{ target.category_name }}」{{ money(target) }}？</p>
        <NAlert v-if="deleteError" type="error" role="alert">{{ deleteError }}</NAlert>
        <div class="ledger-actions">
          <NButton :disabled="deleting" @click="showDelete = false">取消</NButton>
          <NButton type="error" :loading="deleting" :disabled="deleting" @click="remove">删除账目</NButton>
        </div>
      </NModal>
    </template>
  </DeskFrame>
</template>

<style scoped>
.ledger-filters {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.1fr) minmax(0, 0.8fr) minmax(0, 1fr) auto;
  align-items: end;
  gap: 12px;
  padding: 16px 0 20px;
}

.filter-field { min-width: 0; display: grid; gap: 4px; font-size: 14px; color: var(--ledger-muted); }
.ledger-list { background: var(--ledger-panel); border-block: 1px solid var(--ledger-rule); }
.ledger-notice { margin: 0 0 12px; }
.ledger-state { margin: 0; padding: 40px 16px; text-align: center; color: var(--ledger-muted); }
.ledger-state p { margin: 0 0 12px; }
.records { width: 100%; border-collapse: collapse; text-align: left; }
.records th, .records td { padding: 12px 10px; border-bottom: 1px solid var(--ledger-rule); vertical-align: top; }
.records th { font-size: 14px; color: var(--ledger-muted); font-weight: 600; }
.records th:first-child, .records td:first-child { padding-left: 16px; }
.records th:last-child, .records td:last-child { padding-right: 16px; }
.records .record-category { min-width: 72px; overflow-wrap: anywhere; }
.record-note { width: 35%; overflow-wrap: anywhere; white-space: pre-wrap; }
.record-actions { min-width: 112px; white-space: nowrap; }
.record-actions button + button { margin-left: 12px; }
.record-date, .money { font-variant-numeric: tabular-nums; white-space: nowrap; }
.money { text-align: right; }
.record-amount.income { color: var(--ledger-income); }
.record-amount.expense { color: var(--ledger-danger); }
.ledger-pagination { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 16px; font-size: 14px; }
.mobile-pagination { display: none; }
.ledger-actions, .category-links { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.ledger-actions { justify-content: flex-end; margin-top: 16px; }
.category-picker { display: grid; gap: 6px; width: 100%; }
.category-links, .helper-text { color: var(--ledger-muted); font-size: 14px; }
.category-links a { color: var(--ledger-accent); text-underline-offset: 2px; }
.category-links a:focus-visible { outline: 2px solid var(--ledger-accent); outline-offset: 2px; }

@media (max-width: 720px) {
  .ledger-filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ledger-filters > button { justify-self: start; }
  .records, .records tbody { display: block; }
  .records thead { display: none; }
  .records tr { display: grid; gap: 4px 12px; padding: 12px;
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-areas: "category amount" "date type" "note note" "actions actions";
    border-bottom: 1px solid var(--ledger-rule); }
  .records td, .records td:first-child, .records td:last-child { padding: 0; border: 0; }
  .record-date { grid-area: date; }
  .record-type { grid-area: type; text-align: right; }
  .record-date, .record-type { color: var(--ledger-muted); font-size: 14px; }
  .record-category { grid-area: category; font-weight: 600; }
  .record-note { grid-area: note; width: auto; }
  .record-note:has(.no-note) { display: none; }
  .record-amount { grid-area: amount; }
  .record-actions { grid-area: actions; justify-self: end; }
  .desktop-pagination { display: none; }
  .mobile-pagination { display: flex; }
}
</style>
