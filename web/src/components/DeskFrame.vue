<script setup>
import { NButton, NCard, NConfigProvider, dateZhCN } from "naive-ui";
import { useRouter } from "vue-router";

import AppBrand from "./AppBrand.vue";
import { useAuthStore } from "../stores/auth";

defineProps({
  title: { type: String, required: true },
  description: { type: String, default: "" },
  ledger: Boolean,
});

const auth = useAuthStore();
const router = useRouter();

const ledgerLinks = [
  { name: "home", text: "首页" },
  { name: "transactions", text: "收支记录" },
  { name: "categories", text: "分类管理" },
  { name: "budgets", text: "预算管理" },
];

const ledgerTokens = {
  "--ledger-font": '"Source Sans 3", "Source Han Sans SC", "PingFang SC", "Microsoft YaHei", sans-serif',
  "--ledger-serif": '"Source Han Serif SC", "Songti SC", SimSun, serif',
  "--ledger-accent": "#375A7F",
  "--ledger-accent-hover": "#2E4B6A",
  "--ledger-accent-pressed": "#263E57",
  "--ledger-text": "#24282D",
  "--ledger-muted": "#556472",
  "--ledger-background": "#F5F6F7",
  "--ledger-panel": "#FAFBFC",
  "--ledger-rule": "#D3DCE3",
  "--ledger-control": "#6C7E8F",
  "--ledger-danger": "#8C3D40",
  "--ledger-income": "#34614F",
};

const ledgerTheme = {
  common: {
    fontFamily: ledgerTokens["--ledger-font"],
    primaryColor: ledgerTokens["--ledger-accent"],
    primaryColorHover: ledgerTokens["--ledger-accent-hover"],
    primaryColorPressed: ledgerTokens["--ledger-accent-pressed"],
    primaryColorSuppl: ledgerTokens["--ledger-accent"],
    errorColor: ledgerTokens["--ledger-danger"],
    errorColorHover: "#7B3538",
    errorColorPressed: "#6D2B30",
    errorColorSuppl: ledgerTokens["--ledger-danger"],
    bodyColor: ledgerTokens["--ledger-background"],
    cardColor: ledgerTokens["--ledger-panel"],
    inputColor: ledgerTokens["--ledger-panel"],
    modalColor: ledgerTokens["--ledger-panel"],
    popoverColor: ledgerTokens["--ledger-panel"],
    textColorBase: ledgerTokens["--ledger-text"],
    textColor1: ledgerTokens["--ledger-text"],
    textColor2: ledgerTokens["--ledger-text"],
    textColor3: ledgerTokens["--ledger-muted"],
    baseColor: ledgerTokens["--ledger-panel"],
    borderColor: ledgerTokens["--ledger-control"],
    dividerColor: ledgerTokens["--ledger-rule"],
    borderRadius: "4px",
    borderRadiusSmall: "4px",
    lineHeight: "1.5",
  },
  Card: { borderRadius: "8px" },
  Dialog: { borderRadius: "8px" },
  Button: { textColorPrimary: ledgerTokens["--ledger-panel"] },
  Form: { labelFontWeight: "600" },
};

async function onLogout() {
  await auth.logout();
  router.push({ name: "login" });
}
</script>

<template>
  <NConfigProvider v-if="ledger" class="ledger" :theme-overrides="ledgerTheme" :date-locale="dateZhCN" :style="ledgerTokens">
    <header class="ledger-header">
      <div class="ledger-container ledger-header-content">
        <router-link class="ledger-brand" :to="{ name: 'home' }" aria-label="finsense 账本">
          <AppBrand text-only />
        </router-link>
        <nav class="ledger-navigation" aria-label="账本">
          <router-link v-for="link in ledgerLinks" :key="link.name" :to="{ name: link.name }">{{ link.text }}</router-link>
        </nav>
        <NButton class="ledger-logout" @click="onLogout">退出</NButton>
      </div>
    </header>
    <main class="ledger-container ledger-main">
      <div class="ledger-heading">
        <h1>{{ title }}</h1>
        <slot name="actions" />
      </div>
      <p v-if="description" class="ledger-description">{{ description }}</p>
      <slot />
    </main>
    <div id="ledger-dialogs"></div>
  </NConfigProvider>
  <main v-else class="desk">
    <header class="desk-header">
      <AppBrand />
      <NButton round @click="onLogout">退出</NButton>
    </header>
    <NCard class="desk-card" :content-style="{ padding: 'clamp(24px, 5vw, 48px)' }">
      <h1>{{ title }}</h1>
      <p class="desk-description">{{ description }}</p>
      <slot />
    </NCard>
  </main>
</template>

<style scoped>
.desk {
  width: min(100%, 968px);
  margin: 0 auto;
  padding: 32px 24px;
}

.desk-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 32px;
}

.desk-card {
  border-color: var(--app-border);
}

h1 {
  margin: 0;
  color: var(--app-text);
  font-size: clamp(1.625rem, 5vw, 2.25rem);
  line-height: 1.2;
  letter-spacing: -0.04em;
  overflow-wrap: anywhere;
}

.desk-description {
  margin: 8px 0 0;
  color: var(--app-muted);
}

.ledger {
  min-height: 100vh;
  background: var(--ledger-background);
  color: var(--ledger-text);
  font: 16px/1.5 var(--ledger-font);
}

.ledger-container {
  width: min(100%, 1248px);
  margin-inline: auto;
  padding-inline: 32px;
}

.ledger-header {
  border-bottom: 1px solid var(--ledger-rule);
  background: var(--ledger-panel);
}

.ledger-header-content {
  display: grid;
  grid-template-columns: auto 1fr auto;
  align-items: center;
  column-gap: 32px;
  min-height: 68px;
}

.ledger-brand {
  --app-text: var(--ledger-text);
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  text-decoration: none;
}

.ledger-navigation {
  display: flex;
  align-items: center;
  gap: 24px;
}

.ledger-navigation a {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: var(--ledger-muted);
  text-decoration: none;
  text-underline-offset: 6px;
}

.ledger-navigation a:hover,
.ledger-navigation a[aria-current="page"] {
  color: var(--ledger-accent);
  text-decoration: underline;
  text-decoration-thickness: 2px;
}

.ledger-navigation a[aria-current="page"] {
  font-weight: 600;
}

.ledger-logout {
  min-height: 40px;
  justify-self: end;
}

.ledger-main {
  padding-block: 32px 48px;
}

.ledger-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 24px;
}

.ledger-heading h1 {
  color: var(--ledger-text);
  font: 700 32px/1.5 var(--ledger-serif);
  letter-spacing: 0;
}

.ledger-description {
  margin: 0 0 16px;
  color: var(--ledger-muted);
}

.ledger :deep(:is(a, button, input, textarea):focus-visible) {
  outline: 2px solid var(--ledger-accent);
  outline-offset: 2px;
}

.ledger :deep(.ledger-dialog) {
  width: min(calc(100vw - 32px), var(--ledger-dialog-width, 480px));
  max-height: calc(100dvh - 32px);
  border: 1px solid var(--ledger-rule);
  box-shadow: 0 8px 24px rgb(36 40 45 / 10%);
}

.ledger :deep(.ledger-dialog > .n-card__content) {
  min-height: 0;
  overflow-y: auto;
}

.ledger :deep(.ledger-dialog .n-card-header__main) {
  font-family: var(--ledger-serif);
  font-weight: 700;
  overflow-wrap: anywhere;
}

@media (max-width: 720px) {
  .ledger-container {
    padding-inline: 16px;
  }

  .ledger-header-content {
    grid-template-columns: 1fr auto;
    min-height: 0;
    padding-block: 8px 0;
  }

  .ledger-navigation {
    grid-column: 1 / -1;
    grid-row: 2;
    flex-wrap: wrap;
    column-gap: 16px;
    row-gap: 0;
  }

  .ledger-main {
    padding-block: 24px 32px;
  }

  .ledger-heading {
    margin-bottom: 16px;
  }

  .ledger-heading h1 {
    font-size: 26px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ledger :deep(*) {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}

@media (max-width: 600px) {
  .desk {
    padding: 20px 16px;
  }

  .desk-header {
    margin-bottom: 24px;
  }
}
</style>
