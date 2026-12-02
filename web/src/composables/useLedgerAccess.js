import { onScopeDispose, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { useAuthStore } from "../stores/auth";

export function useLedgerAccess() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const forbidden = ref(false);
  let active = true;
  onScopeDispose(() => { active = false; });

  function handleAccessError(error) {
    if (!active) return true;
    if (error?.response?.status === 401) {
      const redirect = route.fullPath;
      auth.clear();
      router.replace({ name: "login", query: { redirect } });
      return true;
    }
    if (error?.response?.data?.code === "ROLE_FORBIDDEN") {
      forbidden.value = true;
      auth.ready = false;
      return true;
    }
    return false;
  }

  return { forbidden, handleAccessError };
}
