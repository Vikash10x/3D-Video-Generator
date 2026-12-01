import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchSystemHealth } from '../api/health';
import type { BackendHealthResponse } from '../types';

export interface UseSystemHealthResult {
  health: BackendHealthResponse | null;
  loading: boolean;
  error: string | null;
  refresh: () => void;
}

/**
 * Fetches live system health from /api/health with loading, error, retry,
 * and AbortController cleanup on unmount or re-fetch.
 */
export function useSystemHealth(): UseSystemHealthResult {
  const [health, setHealth] = useState<BackendHealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadHealth = useCallback(async () => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const data = await fetchSystemHealth(controller.signal);
      if (!controller.signal.aborted) {
        setHealth(data);
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : 'Unable to reach backend API');
        setHealth(null);
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadHealth();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadHealth]);

  return {
    health,
    loading,
    error,
    refresh: () => {
      void loadHealth();
    },
  };
}
