<script setup>
import { NTag } from "naive-ui";

import DeskFrame from "../components/DeskFrame.vue";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
</script>

<template>
  <DeskFrame :title="`你好，${auth.user?.username ?? ''}`" description="还没有收支记录。记账功能下一步开放。">
    <div class="ledger-balance">
      <span>本月结余</span>
      <NTag round :bordered="false">尚无账目</NTag>
    </div>
  </DeskFrame>
</template>

<style scoped>
.ledger-balance {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 28px;
  padding-top: 18px;
  border-top: 1px solid var(--app-border);
  color: var(--app-text);
  font-weight: 600;
}
</style>
