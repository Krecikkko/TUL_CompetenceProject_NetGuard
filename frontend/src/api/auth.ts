import { apiFetch } from './client'

export interface AuthUser {
  username: string
  is_staff: boolean
}

interface CsrfResponse {
  csrfToken: string
}

async function csrfToken(): Promise<string> {
  const response = await apiFetch<CsrfResponse>('/auth/csrf/')
  return response.csrfToken
}

export async function fetchCurrentUser(): Promise<AuthUser> {
  return apiFetch<AuthUser>('/auth/me/')
}

export async function login(username: string, password: string): Promise<AuthUser> {
  const token = await csrfToken()
  return apiFetch<AuthUser>('/auth/login/', undefined, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': token,
    },
    body: JSON.stringify({ username, password }),
  })
}

export async function logout(): Promise<void> {
  const token = await csrfToken()
  await apiFetch<{ detail: string }>('/auth/logout/', undefined, {
    method: 'POST',
    headers: {
      'X-CSRFToken': token,
    },
  })
}
