<script setup>
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { errorMessage } from "../api/http";
import AuthFrame from "../components/AuthFrame.vue";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

const username = ref("");
const password = ref("");
const error = ref("");
const pending = ref(false);

async function onSubmit() {
  error.value = "";
  pending.value = true;
  try {
    await auth.login(username.value, password.value);
    const redirect = route.query.redirect;
    const target = typeof redirect === "string" && /^\/(?![/\\])/.test(redirect)
      ? router.resolve(redirect)
      : null;
    router.push(target?.meta.requiresAuth ? target.fullPath : { name: "home" });
  } catch (err) {
    error.value = errorMessage(err, "登录失败，请稍后再试");
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <AuthFrame
    v-model:username="username"
    v-model:password="password"
    title="登录"
    description="登录后只能查看和记录自己的账。"
    password-autocomplete="current-password"
    :error="error"
    :pending="pending"
    @submit="onSubmit"
  >
    <template #links>没有账号，<router-link to="/register">去注册</router-link></template>
  </AuthFrame>
</template>
