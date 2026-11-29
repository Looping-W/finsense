<script setup>
import { NButton, NCard } from "naive-ui";
import { useRouter } from "vue-router";

import AppBrand from "./AppBrand.vue";
import { useAuthStore } from "../stores/auth";

defineProps({
  title: { type: String, required: true },
  description: { type: String, required: true },
});

const auth = useAuthStore();
const router = useRouter();

async function onLogout() {
  await auth.logout();
  router.push({ name: "login" });
}
</script>

<template>
  <main class="desk">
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

@media (max-width: 600px) {
  .desk {
    padding: 20px 16px;
  }

  .desk-header {
    margin-bottom: 24px;
  }
}
</style>
