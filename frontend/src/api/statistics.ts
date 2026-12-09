import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import type { Statistics } from './types'

export async function fetchStatistics(): Promise<Statistics> {
  return apiFetch<Statistics>('/statistics/')
}

/** Totals over the whole database (the list endpoints return one page only). */
export function useStatistics(refetchInterval: number | false = 30000) {
  return useQuery<Statistics, Error>({
    queryKey: ['statistics'],
    queryFn: fetchStatistics,
    refetchInterval,
  })
}
