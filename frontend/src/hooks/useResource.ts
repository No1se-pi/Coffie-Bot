import { useCallback, useEffect, useRef, useState } from "react";

export interface ResourceState<T> {
  data: T | null;
  loading: boolean;
  error: Error | null;
  reload: () => Promise<void>;
}

export function useResource<T>(
  loader: () => Promise<T>,
  dependencies: readonly unknown[] = [],
  refreshOnResume = false,
): ResourceState<T> {
  const loaderRef = useRef(loader);
  const requestId = useRef(0);
  loaderRef.current = loader;
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const reload = useCallback(async () => {
    const currentRequest = ++requestId.current;
    setLoading(true);
    setError(null);
    try {
      const result = await loaderRef.current();
      if (currentRequest === requestId.current) setData(result);
    } catch (reason) {
      if (currentRequest === requestId.current) {
        setError(
          reason instanceof Error ? reason : new Error("Неизвестная ошибка"),
        );
      }
    } finally {
      if (currentRequest === requestId.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    return () => {
      requestId.current += 1;
    };
    // The caller controls reload boundaries with explicit dependency values.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reload, ...dependencies]);

  useEffect(() => {
    if (!refreshOnResume) return;
    const resume = () => {
      if (document.visibilityState === "visible") void reload();
    };
    document.addEventListener("visibilitychange", resume);
    window.addEventListener("online", resume);
    return () => {
      document.removeEventListener("visibilitychange", resume);
      window.removeEventListener("online", resume);
    };
  }, [refreshOnResume, reload]);
  return { data, loading, error, reload };
}
