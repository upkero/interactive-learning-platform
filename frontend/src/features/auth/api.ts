import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient, unwrap, qk } from "@/shared/api";
import type { paths } from "@/shared/api/schema";
import { useSession } from "@/shared/api/query-provider";

export type LoginCredentials =
  paths["/api/v1/auth/login"]["post"]["requestBody"]["content"]["application/json"];

export type RegisterCredentials =
  paths["/api/v1/auth/register"]["post"]["requestBody"]["content"]["application/json"];

export async function login(credentials: LoginCredentials) {
  return unwrap(apiClient.POST("/api/v1/auth/login", { body: credentials }));
}

export async function register(credentials: RegisterCredentials) {
  return unwrap(apiClient.POST("/api/v1/auth/register", { body: credentials }));
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: login,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: qk.me, exact: true }),
  });
}

export function useRegister() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: register,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: qk.me, exact: true }),
  });
}

export function useLogout() {
  const { signOut } = useSession();
  return useMutation({ mutationFn: signOut });
}
