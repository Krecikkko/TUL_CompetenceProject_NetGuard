import { afterEach, describe, expect, it, vi } from 'vitest'
import { login } from './auth'

describe('authentication API', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('fetches a CSRF token before creating an authenticated session', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ csrfToken: 'csrf-token' }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ username: 'analyst', is_staff: false }),
      })
    vi.stubGlobal('fetch', fetchMock)

    await expect(login('analyst', 'password')).resolves.toEqual({
      username: 'analyst',
      is_staff: false,
    })

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      '/api/auth/csrf/',
      expect.objectContaining({ credentials: 'same-origin' }),
    )
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      '/api/auth/login/',
      expect.objectContaining({
        method: 'POST',
        credentials: 'same-origin',
        headers: expect.objectContaining({ 'X-CSRFToken': 'csrf-token' }),
        body: JSON.stringify({ username: 'analyst', password: 'password' }),
      }),
    )
  })
})
