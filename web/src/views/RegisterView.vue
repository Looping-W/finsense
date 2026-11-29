<script setup>
import { ref } from "vue";
import { useRouter } from "vue-router";

import { errorMessage } from "../api/http";
import AuthFrame from "../components/AuthFrame.vue";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const router = useRouter();

const username = ref("");
const password = ref("");
const error = ref("");
const pending = ref(false);

async function onSubmit() {
  error.value = "";
  pending.value = true;
  try {
    await auth.register(username.value, password.value);
    router.push({ name: "home" });
  } catch (err) {
    error.value = errorMessage(err, "注册失败，请稍后再试");
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <AuthFrame
    v-model:username="username"
    v-model:password="password"
    title="注册"
    description="注册后只能查看和记录自己的账。"
    password-autocomplete="new-password"
    :error="error"
    :pending="pending"
    @submit="onSubmit"
  >
    <template #links>已有账号，<router-link to="/login">去登录</router-link></template>
  </AuthFrame>
</template>
