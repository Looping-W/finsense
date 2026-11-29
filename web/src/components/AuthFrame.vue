<script setup>
import { NAlert, NButton, NConfigProvider, NInput } from "naive-ui";

defineProps({
  title: { type: String, required: true },
  description: { type: String, required: true },
  passwordAutocomplete: { type: String, required: true },
  error: { type: String, default: "" },
  pending: Boolean,
});

const username = defineModel("username", { type: String, required: true });
const password = defineModel("password", { type: String, required: true });
const emit = defineEmits(["submit"]);

const authTheme = {
  common: {
    fontFamily: "var(--auth-font)",
    primaryColor: "#375a7f",
    primaryColorHover: "#2e4b6a",
    primaryColorPressed: "#263e57",
    primaryColorSuppl: "#375a7f",
    borderRadius: "4px",
    heightLarge: "44px",
    borderColor: "#6c7e8f",
    inputColor: "#fafbfc",
  },
  Button: {
    textColorPrimary: "#fafbfc",
    textColorHoverPrimary: "#fafbfc",
    textColorPressedPrimary: "#fafbfc",
    textColorFocusPrimary: "#fafbfc",
  },
};
</script>

<template>
  <NConfigProvider abstract :theme-overrides="authTheme">
    <main class="auth-page" :style="{ '--auth-accent': authTheme.common.primaryColor }">
      <div class="auth-pane">
        <header class="auth-brand">finsense</header>
        <section class="auth-content" aria-labelledby="auth-title">
          <h1 id="auth-title">{{ title }}</h1>
          <p class="auth-description">{{ description }}</p>

          <form class="auth-form" @submit.prevent="emit('submit')">
            <div class="field">
              <label for="auth-username">用户名</label>
              <NInput
                v-model:value="username"
                size="large"
                placeholder=""
                :input-props="{ id: 'auth-username', name: 'username', autocomplete: 'username', required: true }"
              />
            </div>
            <div class="field">
              <label for="auth-password">密码</label>
              <NInput
                v-model:value="password"
                type="password"
                size="large"
                placeholder=""
                :input-props="{ id: 'auth-password', name: 'password', autocomplete: passwordAutocomplete, required: true }"
              />
            </div>
            <NAlert v-if="error" type="error" role="alert">{{ error }}</NAlert>
            <NButton type="primary" attr-type="submit" size="large" block :loading="pending" :disabled="pending">
              {{ pending ? `正在${title}` : title }}
            </NButton>
          </form>

          <p class="auth-links"><slot name="links" /></p>
        </section>
      </div>
      <div class="auth-visual" aria-hidden="true"></div>
    </main>
  </NConfigProvider>
</template>

<style scoped>
.auth-page {
  --auth-font: "Source Sans 3", "Source Han Sans SC", "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif;
  --auth-ink: #24282d;
  --auth-muted: #556472;
  display: grid;
  min-height: 100svh;
  background: #f5f6f7;
  color: var(--auth-ink);
  font: 400 1rem/1.5 var(--auth-font);
}

.auth-pane {
  display: grid;
  grid-template-rows: auto 1fr;
  min-width: 0;
  width: 100%;
  max-width: 460px;
  justify-self: center;
  padding: 24px 24px 32px;
}

.auth-brand {
  font-size: 1.3125rem;
  font-weight: 700;
  letter-spacing: -0.045em;
}

.auth-content {
  align-self: start;
  width: min(100%, 400px);
  margin-top: clamp(40px, 10svh, 72px);
}

h1 {
  margin: 0;
  font: 700 1.625rem/1.5 "Source Han Serif SC", "Songti SC", SimSun, serif;
  letter-spacing: 0.015em;
}

.auth-description {
  margin: 6px 0 26px;
  color: var(--auth-muted);
  font-size: 0.9375rem;
}

.auth-form, .field {
  display: grid;
}

.auth-form {
  gap: 14px;
}

.field {
  gap: 5px;
}

.field label {
  font-size: 0.875rem;
  font-weight: 600;
}

.auth-links {
  margin: 18px 0 0;
  color: var(--auth-muted);
  font-size: 0.875rem;
}

:slotted(a) {
  color: var(--auth-accent);
  text-underline-offset: 3px;
}

.auth-visual {
  display: none;
}

@media (min-width: 701px) {
  .auth-page {
    grid-template-columns: minmax(0, 44fr) minmax(0, 56fr);
  }

  .auth-pane {
    max-width: none;
    padding: 30px clamp(24px, 5vw, 72px) 38px;
  }

  .auth-content {
    align-self: center;
    margin-top: 18px;
  }

  h1 {
    font-size: 2rem;
  }

  .auth-visual {
    display: block;
    background: #e7edf2 url("../assets/auth-ledger.webp") center / cover no-repeat;
  }
}
</style>
