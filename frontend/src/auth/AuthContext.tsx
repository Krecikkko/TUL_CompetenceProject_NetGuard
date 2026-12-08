import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import { AuthContext } from './context'
import {
  fetchCurrentUser,
  login as loginRequest,
  logout as logoutRequest,
  type AuthUser,
} from '@/api/auth'

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Authentication request failed.'
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const checkSession = async () => {
      try {
        const currentUser = await fetchCurrentUser()
        if (active) {
          setUser(currentUser)
          setError(null)
        }
      } catch (requestError: unknown) {
        if (!active) return
        if (requestError instanceof ApiError && [401, 403].includes(requestError.status)) {
          setUser(null)
          setError(null)
        } else {
          setError(errorMessage(requestError))
        }
      } finally {
        if (active) setLoading(false)
      }
    }

    void checkSession()
    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (username: string, password: string) => {
    setError(null)
    try {
      const authenticatedUser = await loginRequest(username, password)
      setUser(authenticatedUser)
      queryClient.clear()
      return true
    } catch (requestError: unknown) {
      setError(errorMessage(requestError))
      return false
    }
  }, [queryClient])

  const logout = useCallback(async () => {
    setError(null)
    try {
      await logoutRequest()
      setUser(null)
      queryClient.clear()
    } catch (requestError: unknown) {
      setError(errorMessage(requestError))
    }
  }, [queryClient])

  const value = useMemo(
    () => ({ user, loading, error, login, logout }),
    [user, loading, error, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
