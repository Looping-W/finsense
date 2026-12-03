<script setup>
import { computed, onScopeDispose, ref, watch } from "vue";
import { NAlert, NButton, NDatePicker, NSkeleton } from "naive-ui";
import { useRoute, useRouter } from "vue-router";

import { AUTH_TOKEN_KEY } from "../api/http";
import { getMonthStats } from "../api/stats";
import { monthInShanghai, shiftMonth } from "../calendar-month.js";
import DeskFrame from "../components/DeskFrame.vue";
import StatsChart from "../components/StatsChart.vue";
import { useLedgerAccess } from "../composables/useLedgerAccess";
import { money, monthLabel } from "../dashboard-format.js";
import { resolveDashboardMonth } from "../dashboard-month.js";
import { useAuthStore } from "../stores/auth";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const { forbidden, handleAccessError } = useLedgerAccess();
const ownerToken = auth.token;
const headers = { Authorization: `Bearer ${ownerToken}` };

const currentMonth = ref(monthInShanghai());
const month = ref(currentMonth.value);
const result = ref(null);
const loading = ref(false);
const readError = ref(false);
const monthNotice = ref("");
const previousMonth = computed(() => shiftMonth(month.value, -1));
const nextMonth = computed(() => month.value < currentMonth.value ? shiftMonth(month.value, 1) : null);
const yearRange = computed(() => [1000, Number(currentMonth.value.slice(0, 4)) + 1]);
const monthInTrend = computed(() => result.value?.trend.some((item) => item.month === result.value.current_month));
const recordedTrend = computed(() => result.value?.trend.some((item) => item.has_records));
const budgetLabels = { within_budget: "预算内", exhausted: "已用完", overspent: "已超支" };
const change = computed(() => {
  if (!result.value?.has_records) return "";
  const { expense_change: amount, expense_change_pct: percentage } = result.value.mom;
  if (amount === null) return "上月暂无记录";
  const difference = amount === "0.00" ? "与上月持平"
    : amount.startsWith("-") ? `较上月少 ${money(amount.slice(1))}` : `较上月多 ${money(amount)}`;
  if (percentage === null) return `${difference} · 上月支出为 ¥0.00`;
  return `${difference} · ${percentage.startsWith("-") || percentage === "0.00" ? "" : "+"}${percentage.replace(/^-/, "−")}%`;
});

let active = true;
let pending;

function sameSession() {
  if (!active) return false;
  if (localStorage.getItem(AUTH_TOKEN_KEY) === ownerToken) return true;
  active = false;
  pending?.abort();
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
  pending?.abort();
  window.removeEventListener("storage", onStorage);
});

function writeMonthQuery(value) {
  const query = { ...route.query };
  if (value === undefined) delete query.month;
  else query.month = value;
  return router.replace({ name: "home", query, hash: route.hash });
}

function syncMonthFromUrl(value) {
  if (route.name !== "home") return;
  const selection = resolveDashboardMonth(value);
  currentMonth.value = selection.currentMonth;
  month.value = selection.month;
  if (selection.reason) {
    monthNotice.value = selection.reason === "future" ? "月份不能晚于本月，已显示本月。" : "月份无效，已显示本月。";
    writeMonthQuery(undefined);
  } else if (value !== undefined) {
    monthNotice.value = "";
  }
}

function refreshCurrentMonth() {
  currentMonth.value = monthInShanghai();
}

function changeMonth(value) {
  const selection = resolveDashboardMonth(value);
  currentMonth.value = selection.currentMonth;
  if (selection.reason) return;
  month.value = selection.month;
  monthNotice.value = "";
  writeMonthQuery(value);
}

function onPickerShow(show) {
  if (show) refreshCurrentMonth();
}

function monthDisabled(timestamp) {
  const date = new Date(timestamp);
  const value = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
  return date.getFullYear() < 1000 || date.getFullYear() > 9999 || value > currentMonth.value;
}

function labelMonthPicker(picker) {
  picker?.$el.querySelector("input")?.setAttribute("aria-labelledby", "dashboard-month-label");
}

async function readMonth() {
  if (forbidden.value || !sameSession()) return;
  pending?.abort();
  const request = new AbortController();
  pending = request;
  const selected = month.value;
  loading.value = true;
  readError.value = false;
  result.value = null;
  try {
    const data = await getMonthStats(selected, headers, request.signal);
    if (pending === request && month.value === selected && sameSession()) result.value = data;
  } catch (error) {
    if (pending === request && month.value === selected && sameSession() && !handleAccessError(error)) readError.value = true;
  } finally {
    if (pending === request && active) loading.value = false;
  }
}

watch(() => route.query.month, syncMonthFromUrl, { immediate: true });
watch(month, readMonth, { immediate: true });
</script>

<template>
  <DeskFrame ledger title="首页仪表盘">
    <template #actions>
      <div v-if="!forbidden" class="month-controls" role="group" aria-label="统计月份">
        <span id="dashboard-month-label">月份</span>
        <NButton class="previous-month" :disabled="!previousMonth" @click="changeMonth(previousMonth)">上一月</NButton>
        <NDatePicker
          :ref="labelMonthPicker" class="month-picker" type="month" :formatted-value="month"
          value-format="yyyy-MM" format="yyyy 年 M 月" :is-date-disabled="monthDisabled"
          :year-range="yearRange" :actions="['confirm']"
          @update:show="onPickerShow" @update:formatted-value="changeMonth"
        />
        <NButton class="next-month" :disabled="!nextMonth" @click="changeMonth(nextMonth)">下一月</NButton>
        <NButton v-if="month !== currentMonth" class="current-month" text type="primary" @click="changeMonth()">回到本月</NButton>
      </div>
    </template>

    <NAlert v-if="forbidden" type="warning" role="alert">
      仅普通用户可访问。<router-link :to="{ name: 'admin' }">前往管理页</router-link>
    </NAlert>
    <template v-else>
      <p v-if="monthNotice" class="state" role="status">{{ monthNotice }}</p>
      <section v-if="loading" aria-busy="true">
        <p class="state" role="status">正在加载该月统计…</p>
        <div class="summary" aria-hidden="true">
          <div v-for="index in 4" :key="index" class="metric"><NSkeleton height="72px" :animated="false" /></div>
        </div>
        <div class="charts" aria-hidden="true">
          <NSkeleton height="240px" :animated="false" />
          <NSkeleton height="240px" :animated="false" />
        </div>
      </section>
      <NAlert v-else-if="readError" type="error" role="alert">
        无法加载该月统计。 <NButton text @click="readMonth">重新加载</NButton>
      </NAlert>
      <template v-else-if="result">
        <p v-if="!result.has_records" class="state">
          本月暂无记录 <router-link :to="{ name: 'transactions' }">前往收支记录</router-link>
        </p>
        <dl class="summary" :aria-label="`${monthLabel(result.month)}收支概况`">
          <div class="metric">
            <dt>收入</dt><dd class="figure">{{ money(result.income) }}</dd>
          </div>
          <div class="metric">
            <dt>支出</dt><dd class="figure">{{ money(result.expense) }}</dd>
            <dd v-if="result.month === result.current_month" class="detail">本月至今 vs 上月整月</dd>
            <dd v-if="change" class="detail">{{ change }}</dd>
          </div>
          <div class="metric">
            <dt>收支结余</dt><dd class="figure">{{ money(result.balance) }}</dd>
          </div>
          <div class="metric">
            <dt>预算使用</dt>
            <template v-if="result.budget.status === 'unset'">
              <dd class="figure text-figure">未设置预算</dd>
              <dd class="detail">已用 {{ money(result.budget.used) }}</dd>
              <dd class="detail"><router-link :to="{ name: 'budgets' }">前往预算管理</router-link></dd>
            </template>
            <template v-else>
              <dd class="figure">{{ result.budget.used_pct }}%</dd>
              <dd class="detail">{{ money(result.budget.used) }} / {{ money(result.budget.total) }}</dd>
              <dd class="detail" :class="{ overspent: result.budget.status === 'overspent' }">
                {{ budgetLabels[result.budget.status] }}
                {{ result.budget.status === 'overspent' ? money(result.budget.diff.slice(1)) : `· 剩余 ${money(result.budget.diff)}` }}
              </dd>
            </template>
          </div>
        </dl>

        <div class="charts">
          <section class="chart-panel" aria-labelledby="category-heading">
            <h2 id="category-heading">分类支出占比</h2>
            <template v-if="result.categories?.length">
              <StatsChart kind="categories" :rows="result.categories" />
              <details>
                <summary>查看分类数据</summary>
                <table aria-label="分类支出占比数据">
                  <thead><tr><th scope="col">分类</th><th scope="col">金额</th><th scope="col">占比</th></tr></thead>
                  <tbody>
                    <tr v-for="item in result.categories" :key="item.category_id">
                      <th scope="row">{{ item.name }}</th><td>{{ money(item.amount) }}</td><td>{{ item.ratio_pct }}%</td>
                    </tr>
                  </tbody>
                </table>
              </details>
            </template>
            <p v-else class="state">{{ result.has_records ? "本月暂无支出" : "本月暂无记录" }}</p>
          </section>

          <section id="trend" class="chart-panel" aria-labelledby="trend-heading">
            <h2 id="trend-heading">月度收支趋势</h2>
            <template v-if="recordedTrend">
              <ul class="legend" aria-label="趋势图例">
                <li><span class="income-mark" aria-hidden="true"></span>收入</li>
                <li><span class="expense-mark" aria-hidden="true"></span>支出</li>
              </ul>
              <StatsChart kind="trend" :rows="result.trend" :current-month="result.current_month" />
            </template>
            <p v-else class="state">这段时间暂无收支记录</p>
            <p v-if="monthInTrend" class="detail">* 本月尚未结束</p>
            <details>
              <summary>查看趋势数据</summary>
              <table aria-label="月度收支趋势数据">
                <thead><tr><th scope="col">月份</th><th scope="col">收入</th><th scope="col">支出</th></tr></thead>
                <tbody>
                  <tr v-for="item in result.trend" :key="item.month">
                    <th scope="row">
                      {{ monthLabel(item.month) }}<small v-if="item.month === result.current_month">本月尚未结束</small>
                    </th>
                    <template v-if="item.has_records"><td>{{ money(item.income) }}</td><td>{{ money(item.expense) }}</td></template>
                    <td v-else colspan="2">暂无记录</td>
                  </tr>
                </tbody>
              </table>
            </details>
          </section>
        </div>
      </template>
    </template>
  </DeskFrame>
</template>

<style scoped>
.month-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.month-controls > span { font-weight: 600; }
.month-picker { width: 152px; }
.summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 0;
  border: 1px solid var(--ledger-rule);
  background: var(--ledger-panel);
}
.metric { min-width: 0; padding: 16px; }
.metric + .metric { border-inline-start: 1px solid var(--ledger-rule); }
.metric dt { font-weight: 600; }
.metric dd { margin: 0; text-align: end; overflow-wrap: anywhere; }
.metric .figure { margin-block: 8px 4px; font-size: clamp(20px, 2.6vw, 28px); font-weight: 600; }
.metric .text-figure { font-size: 18px; }
.figure, .detail, td { font-variant-numeric: tabular-nums; }
.detail, .state { color: var(--ledger-muted); }
.detail { font-size: 14px; }
.state { margin: 0 0 12px; }
.overspent { color: var(--ledger-danger); }
.charts { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 32px; margin-top: 32px; }
.chart-panel { min-width: 0; }
h2 { margin: 0 0 12px; padding-bottom: 8px; border-bottom: 1px solid var(--ledger-rule); font: 700 20px/1.5 var(--ledger-serif); }
.legend { display: flex; gap: 16px; padding: 0; margin: 0; list-style: none; color: var(--ledger-muted); }
.legend li { display: flex; align-items: center; gap: 6px; }
.income-mark, .expense-mark { width: 20px; border-top: 2px solid var(--ledger-income); }
.expense-mark { border-top: 2px dashed var(--ledger-accent); }
a, summary { color: var(--ledger-accent); text-underline-offset: 3px; }
summary { cursor: pointer; width: fit-content; padding-block: 4px; }
summary:focus-visible { outline: 2px solid var(--ledger-accent); outline-offset: 2px; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
th, td { padding: 8px 4px; border-bottom: 1px solid var(--ledger-rule); overflow-wrap: anywhere; }
th:first-child { width: 40%; text-align: start; }
td, th:not(:first-child) { text-align: end; }
tbody th { font-weight: 400; }
small { display: block; color: var(--ledger-muted); }

@media (max-width: 720px) {
  .month-controls { display: grid; width: 100%; grid-template-columns: auto minmax(0, 1fr) auto; }
  .month-controls > span { grid-row: 1; grid-column: 1; }
  .month-controls .current-month { grid-row: 1; grid-column: 2 / 4; justify-self: end; }
  .previous-month, .next-month, .month-picker { grid-row: 2; }
  .month-picker { width: 100%; }
  .summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric { padding: 12px; }
  .metric:nth-child(3) { border-inline-start: 0; }
  .metric:nth-child(n + 3) { border-top: 1px solid var(--ledger-rule); }
  .charts { grid-template-columns: minmax(0, 1fr); gap: 24px; margin-top: 24px; }
}

@media (max-width: 340px) {
  .summary { grid-template-columns: minmax(0, 1fr); }
  .summary .metric + .metric { border-inline-start: 0; border-top: 1px solid var(--ledger-rule); }
}
</style>
