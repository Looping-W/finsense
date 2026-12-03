<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  BarController, BarElement, CategoryScale, Chart, LineController, LineElement,
  LinearScale, PointElement, Tooltip,
} from "chart.js";

import { money, monthLabel } from "../dashboard-format.js";

Chart.register(BarController, BarElement, CategoryScale, LineController, LineElement, LinearScale, PointElement, Tooltip);

const props = defineProps({
  kind: { type: String, required: true },
  rows: { type: Array, required: true },
  currentMonth: { type: String, default: "" },
});

const canvas = ref(null);
const isCategory = computed(() => props.kind === "categories");
const chartHeight = computed(() => isCategory.value ? `${Math.max(172, props.rows.length * 34 + 36)}px` : "236px");
let chart;

function renderChart() {
  chart?.destroy();
  const theme = getComputedStyle(canvas.value);
  const color = (name) => theme.getPropertyValue(`--ledger-${name}`).trim();
  const muted = color("muted");
  const rule = color("rule");
  const accent = color("accent");
  const income = color("income");
  const font = { family: color("font"), size: 12 };
  const selected = isCategory.value ? null : props.rows.at(-1)?.month;
  const marked = (row) => row.month === props.currentMonth;
  const tooltip = {
    backgroundColor: color("text"), titleColor: color("panel"), bodyColor: color("panel"),
    titleFont: font, bodyFont: font,
  };
  const base = {
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "index", intersect: false },
  };

  if (isCategory.value) {
    chart = new Chart(canvas.value, {
      type: "bar",
      data: {
        labels: props.rows.map(({ name }) => name.length > 10 ? `${name.slice(0, 10)}…` : name),
        datasets: [{ data: props.rows.map(({ ratio_pct }) => Number(ratio_pct)), backgroundColor: accent, maxBarThickness: 22 }],
      },
      options: {
        ...base, indexAxis: "y", interaction: { mode: "nearest", axis: "y", intersect: false },
        scales: {
          x: { min: 0, max: 100, ticks: { color: muted, font, callback: (value) => `${value}%` }, grid: { color: rule } },
          y: { ticks: { color: muted, font, autoSkip: false }, grid: { display: false } },
        },
        plugins: { tooltip: { ...tooltip, callbacks: {
          title: ([point]) => props.rows[point.dataIndex].name,
          label: (point) => {
            const row = props.rows[point.dataIndex];
            return `${money(row.amount)} · ${row.ratio_pct}%`;
          },
        } } },
      },
    });
    return;
  }

  const series = [
    { field: "income", label: "收入", color: income, pointStyle: "circle", dash: [] },
    { field: "expense", label: "支出", color: accent, pointStyle: "rect", dash: [5, 4] },
  ];
  chart = new Chart(canvas.value, {
    type: "line",
    data: {
      labels: props.rows.map((row) => `${Number(row.month.slice(5))} 月${marked(row) ? "*" : ""}`),
      datasets: series.map(({ field, label, color: seriesColor, pointStyle, dash }) => ({
        label, pointStyle, borderColor: seriesColor, backgroundColor: seriesColor, borderDash: dash,
        pointRadius: props.rows.map((row) => row.month === selected ? 5 : 3),
        data: props.rows.map((row) => row[field] === null ? null : Number(row[field])), spanGaps: false,
      })),
    },
    options: {
      ...base,
      scales: {
        x: { ticks: { color: muted, font, autoSkip: false, maxRotation: 0 }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { color: muted, font, maxTicksLimit: 5 }, grid: { color: rule } },
      },
      plugins: { tooltip: { ...tooltip, callbacks: {
        title: ([point]) => {
          const row = props.rows[point.dataIndex];
          return `${monthLabel(row.month)}${marked(row) ? " · 本月尚未结束" : ""}`;
        },
        label: (point) => `${point.dataset.label} ${money(props.rows[point.dataIndex][series[point.datasetIndex].field])}`,
      } } },
    },
  });
}

onMounted(renderChart);
watch([() => props.rows, () => props.currentMonth], renderChart, { flush: "post" });
onBeforeUnmount(() => chart?.destroy());
</script>

<template>
  <div :class="{ 'category-viewport': isCategory }">
    <div class="plot" :style="{ height: chartHeight }">
      <canvas ref="canvas" role="img" :aria-label="isCategory ? '分类支出占比' : '月度收支趋势'" />
    </div>
  </div>
</template>

<style scoped>
.category-viewport { max-height: 264px; overflow-y: auto; }
.plot { position: relative; width: 100%; }
</style>
