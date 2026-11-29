<script setup>
import { NConfigProvider, zhCN } from "naive-ui";

const themeOverrides = {
  common: {
    fontFamily: "var(--app-font)",
    primaryColor: "#24634e",
    primaryColorHover: "#1f5644",
    primaryColorPressed: "#194535",
    primaryColorSuppl: "#24634e",
    borderRadius: "10px",
  },
  Card: {
    borderRadius: "24px",
  },
};
</script>

<template>
  <NConfigProvider :locale="zhCN" :theme-overrides="themeOverrides"
    :style="{ '--app-accent': themeOverrides.common.primaryColor }">
    <router-view />
  </NConfigProvider>
</template>

<style>
:root {
  --app-font: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  --app-background: #f4f6f5;
  --app-text: #202927;
  --app-muted: #58655e;
  --app-border: #dde5e0;
  font: 16px/1.55 var(--app-font);
  color: var(--app-text);
  background: var(--app-background);
}

*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
}
</style>
