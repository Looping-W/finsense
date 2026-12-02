<script setup>
defineProps({ textOnly: Boolean });
</script>

<template>
  <p class="brand">
    <span v-if="!textOnly" class="brand-mark" aria-hidden="true"></span>
    finsense
  </p>
</template>

<style scoped>
.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  margin: 0;
  color: var(--app-text);
  font-size: 1.125rem;
  font-weight: 700;
  letter-spacing: -0.025em;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  background: var(--app-accent);
}

.brand-mark::before {
  content: "";
  width: 13px;
  height: 15px;
  border: 1.5px solid #fff;
  border-radius: 3px;
  background: linear-gradient(#fff, #fff) 3px 4px / 5px 1px no-repeat,
              linear-gradient(#fff, #fff) 3px 7px / 5px 1px no-repeat;
}
</style>
