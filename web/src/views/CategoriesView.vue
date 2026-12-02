<script setup>
import { NButton, NForm, NFormItem, NInput, NModal, NRadioButton, NRadioGroup } from "naive-ui";
import { computed, nextTick, onMounted, onUnmounted, reactive, ref } from "vue";

import { createCategory, deleteCategory, getCategories, updateCategory } from "../api/categories";
import { errorMessage } from "../api/http";
import DeskFrame from "../components/DeskFrame.vue";
import { useLedgerAccess } from "../composables/useLedgerAccess";

const types = [
  { value: "expense", label: "支出" },
  { value: "income", label: "收入" },
];

const { forbidden, handleAccessError } = useLedgerAccess();
const categories = ref([]);
const activeType = ref("expense");
const loading = ref(true);
const listError = ref("");
const notice = ref("");
let listRequest = 0;
let active = true;

const sections = computed(() => types.map((type) => {
  const entries = categories.value.filter((category) => category.type === type.value);
  return {
    ...type,
    defaults: entries.filter((category) => category.is_default),
    custom: entries.filter((category) => !category.is_default),
  };
}));

async function loadCategories() {
  if (!active) return;
  const request = ++listRequest;
  loading.value = true;
  listError.value = "";
  try {
    const { items } = await getCategories();
    if (request === listRequest) categories.value = items;
  } catch (error) {
    if (request === listRequest && !handleAccessError(error)) {
      listError.value = errorMessage(error, "无法加载分类，请重新加载。");
    }
  } finally {
    if (request === listRequest) loading.value = false;
  }
}

onMounted(loadCategories);
onUnmounted(() => {
  active = false;
  listRequest += 1;
});

const dialog = reactive({ mode: "create", id: null, type: "expense", name: "" });
const dialogOpen = ref(false);
const saving = ref(false);
const nameError = ref("");
const actionError = ref("");
const categoryInUse = ref(false);
const addButton = ref(null);
const nameInput = ref(null);
let dialogTrigger;

const isDelete = computed(() => dialog.mode === "delete");
const dialogTitle = computed(() => {
  if (isDelete.value) return `删除“${dialog.name}”？`;
  return dialog.mode === "rename" ? "重命名分类" : "新增分类";
});

function openDialog(mode, event, category) {
  const defaultType = window.matchMedia("(max-width: 720px)").matches ? activeType.value : "expense";
  Object.assign(dialog, {
    mode,
    id: category?.id ?? null,
    type: category?.type ?? defaultType,
    name: category?.name ?? "",
  });
  dialogTrigger = event.currentTarget;
  nameError.value = "";
  actionError.value = "";
  categoryInUse.value = false;
  dialogOpen.value = true;
}

function closeDialog() {
  if (!saving.value) dialogOpen.value = false;
}

function restoreDialogFocus() {
  if (dialogTrigger?.isConnected) dialogTrigger.focus();
  if (document.activeElement !== dialogTrigger) addButton.value?.$el.focus();
  dialogTrigger = null;
}

function onNameInput(value) {
  dialog.name = value;
  nameError.value = "";
  actionError.value = "";
}

async function applyChange() {
  if (saving.value) return;
  const name = dialog.name.trim();
  if (!isDelete.value && (!name || [...name].length > 32)) {
    nameError.value = "请输入 1–32 个字符的分类名称。";
    nameInput.value?.focus();
    return;
  }

  saving.value = true;
  nameError.value = "";
  actionError.value = "";
  categoryInUse.value = false;
  notice.value = "";
  try {
    if (dialog.mode === "create") {
      await createCategory({ name, type: dialog.type });
      activeType.value = dialog.type;
      notice.value = "分类已新增。";
    } else if (dialog.mode === "rename") {
      await updateCategory(dialog.id, { name });
      notice.value = "分类已重命名。";
    } else {
      await deleteCategory(dialog.id);
      categories.value = categories.value.filter((category) => category.id !== dialog.id);
      notice.value = "分类已删除。";
    }
    dialogOpen.value = false;
    loadCategories();
  } catch (error) {
    if (handleAccessError(error)) return;
    const code = error?.response?.data?.code;
    if (code === "CATEGORY_NAME_CONFLICT") {
      nameError.value = "此收支类型下已有同名分类";
      nextTick(() => nameInput.value?.focus());
    } else if (code === "CATEGORY_NOT_FOUND") {
      actionError.value = "该分类已不可用，请查看刷新后的分类列表。";
      loadCategories();
    } else {
      categoryInUse.value = code === "CATEGORY_IN_USE";
      actionError.value = errorMessage(error, "操作未完成，请稍后再试。");
      if (code === "DEFAULT_CATEGORY_READ_ONLY") loadCategories();
    }
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <DeskFrame ledger title="分类管理">
    <template #actions>
      <NButton v-if="!forbidden" ref="addButton" class="primary-action" type="primary" @click="openDialog('create', $event)">
        新增分类
      </NButton>
    </template>

    <div v-if="forbidden" class="category-state" role="alert">
      <p>仅普通用户可访问</p>
      <router-link :to="{ name: 'admin' }">前往管理页</router-link>
    </div>
    <template v-else>
      <p v-if="notice" class="category-notice" role="status">{{ notice }}</p>
      <p v-if="loading" class="category-state" role="status">正在加载分类</p>
      <div v-else-if="listError" class="category-state" role="alert">
        <p>{{ listError }}</p>
        <NButton @click="loadCategories">重新加载</NButton>
      </div>

      <template v-if="(!loading && !listError) || categories.length">
        <div class="category-switcher" role="group" aria-label="收支类型">
          <button
            v-for="type in types"
            :key="type.value"
            type="button"
            :aria-pressed="activeType === type.value"
            @click="activeType = type.value"
          >{{ type.label }}</button>
        </div>

        <div class="category-columns" :aria-busy="loading">
          <section
            v-for="section in sections"
            :key="section.value"
            class="category-column"
            :class="{ 'category-column-active': activeType === section.value }"
            :aria-label="`${section.label}分类`"
          >
            <h2 class="category-type">{{ section.label }}</h2>
            <div class="category-group">
              <h3 class="category-source">默认分类</h3>
              <ul v-if="section.defaults.length" class="category-list">
                <li v-for="category in section.defaults" :key="category.id" class="category-row">
                  <span class="category-name">{{ category.name }}</span>
                </li>
              </ul>
              <div v-else class="category-state">
                <p>默认分类尚未准备好</p>
                <NButton size="small" :disabled="loading" @click="loadCategories">重新加载</NButton>
              </div>
            </div>
            <div class="category-group">
              <h3 class="category-source">我的分类</h3>
              <ul v-if="section.custom.length" class="category-list">
                <li v-for="category in section.custom" :key="category.id" class="category-row">
                  <span class="category-name">{{ category.name }}</span>
                  <div class="category-actions">
                    <NButton quaternary size="small" @click="openDialog('rename', $event, category)">重命名</NButton>
                    <NButton quaternary type="error" size="small" @click="openDialog('delete', $event, category)">删除</NButton>
                  </div>
                </li>
              </ul>
              <p v-else class="category-state">暂无自定义{{ section.label }}分类</p>
            </div>
          </section>
        </div>
      </template>
    </template>

    <NModal
      :show="dialogOpen && !forbidden"
      :title="dialogTitle"
      :aria-label="dialogTitle"
      class="ledger-dialog"
      preset="card"
      to="#ledger-dialogs"
      :closable="false"
      :mask-closable="false"
      :close-on-esc="!saving"
      transform-origin="center"
      @update:show="closeDialog"
      @after-leave="restoreDialogFocus"
    >
      <NForm :model="dialog" @submit.prevent="applyChange">
        <template v-if="!isDelete">
          <NFormItem v-if="dialog.mode === 'create'" label="收支类型">
            <NRadioGroup v-model:value="dialog.type" name="category-type" aria-label="收支类型" :disabled="saving">
              <NRadioButton v-for="type in types" :key="type.value" :value="type.value">{{ type.label }}</NRadioButton>
            </NRadioGroup>
          </NFormItem>
          <NFormItem
            label="分类名称"
            :label-props="{ for: 'category-name' }"
            :validation-status="nameError ? 'error' : undefined"
            :feedback="nameError || undefined"
          >
            <NInput
              ref="nameInput"
              :value="dialog.name"
              :disabled="saving"
              :input-props="{
                id: 'category-name',
                'aria-invalid': nameError ? 'true' : undefined,
                'aria-describedby': nameError ? 'category-name-error' : undefined,
              }"
              @update:value="onNameInput"
            />
            <template v-if="nameError" #feedback><span id="category-name-error" role="alert">{{ nameError }}</span></template>
          </NFormItem>
        </template>
        <p v-else class="delete-note">删除后，记账时将无法再选择该分类。</p>

        <p v-if="actionError" class="action-error" role="alert">{{ actionError }}</p>
        <router-link
          v-if="categoryInUse"
          class="category-records-link"
          :to="{ name: 'transactions', query: { type: dialog.type, category_id: dialog.id } }"
        >查看收支记录</router-link>

        <div class="dialog-actions">
          <NButton attr-type="button" :disabled="saving" @click="closeDialog">取消</NButton>
          <NButton attr-type="submit" :type="isDelete ? 'error' : 'primary'" :loading="saving" :disabled="saving">
            {{ isDelete ? '删除分类' : '保存分类' }}
          </NButton>
        </div>
      </NForm>
    </NModal>
  </DeskFrame>
</template>

<style scoped>
.primary-action {
  min-height: 40px;
  font-weight: 600;
}

.category-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border-block: 1px solid var(--ledger-rule);
  background: var(--ledger-panel);
}

.category-column {
  display: grid;
  grid-row: span 3;
  grid-template-rows: subgrid;
}

.category-column + .category-column {
  border-left: 1px solid var(--ledger-rule);
}

.category-type {
  margin: 0;
  padding: 16px 24px;
  border-bottom: 1px solid var(--ledger-rule);
  font: 700 20px/1.5 var(--ledger-serif);
}

.category-source {
  margin: 0;
  padding: 12px 24px 8px;
  color: var(--ledger-muted);
  font-size: 14px;
  font-weight: 600;
}

.category-list {
  display: grid;
  margin: 0;
  padding: 0 24px;
  list-style: none;
}

.category-group {
  padding-bottom: 8px;
}

.category-group + .category-group {
  border-top: 1px solid var(--ledger-rule);
}

.category-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px 16px;
  min-height: 44px;
  padding-block: 6px;
}

.category-row + .category-row {
  border-top: 1px solid var(--ledger-rule);
}

.category-name {
  min-width: 0;
  overflow-wrap: anywhere;
}

.category-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.category-actions :deep(.n-button) {
  min-height: 32px;
}

.category-group > .category-state {
  padding: 8px 24px;
}

.category-state,
.category-notice {
  margin: 0;
  padding: 12px 0;
}

.category-state {
  color: var(--ledger-muted);
}

.category-state p {
  margin: 0 0 8px;
}

.category-state a,
.category-records-link {
  color: var(--ledger-accent);
  text-underline-offset: 3px;
}

.category-notice {
  color: var(--ledger-income);
}

.category-switcher {
  display: none;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

.dialog-actions :deep(.n-button) {
  min-height: 40px;
}

.delete-note,
.action-error {
  margin: 0 0 8px;
}

.action-error {
  color: var(--ledger-danger);
}

@media (max-width: 720px) {
  .category-columns {
    grid-template-columns: 1fr;
  }

  .category-column {
    display: block;
    grid-row: auto;
  }

  .category-column + .category-column {
    border-left: 0;
  }

  .category-column:not(.category-column-active),
  .category-type {
    display: none;
  }

  .category-switcher {
    display: flex;
    gap: 16px;
    margin-bottom: 4px;
  }

  .category-switcher button {
    min-height: 44px;
    padding: 0 8px;
    border: 0;
    border-bottom: 2px solid transparent;
    background: transparent;
    color: var(--ledger-muted);
    font: inherit;
    cursor: pointer;
  }

  .category-switcher button[aria-pressed="true"] {
    border-bottom-color: var(--ledger-accent);
    color: var(--ledger-accent);
    font-weight: 600;
  }

  .category-source,
  .category-list,
  .category-group > .category-state {
    padding-inline: 16px;
  }
}
</style>
