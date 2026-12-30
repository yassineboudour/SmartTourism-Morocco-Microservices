import { useEffect, useState } from 'react';
import { ApiError } from './http';

type State<T> = { status: 'loading' } | { status: 'loaded'; data: T } | { status: 'error'; message: string };

export function useRequest<T>(request: (signal: AbortSignal) => Promise<T>) {
  const [state, setState] = useState<State<T>>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState({ status: 'loading' });
    request(controller.signal).then(data => {
      if (!controller.signal.aborted) setState({ status: 'loaded', data });
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return;
      let message = 'Le service est inaccessible. Vérifiez votre connexion puis réessayez.';
      if (error instanceof ApiError) {
        if (error.kind === 'config') message = 'La configuration du service est incomplète.';
        if (error.kind === 'timeout') message = 'Le service met trop de temps à répondre.';
        if (error.kind === 'payload') message = 'La réponse reçue est illisible. Réessayez.';
        if (error.kind === 'http') message = error.status === 404 ? 'Ce lieu est introuvable.' : 'Le service a refusé la demande.';
      }
      setState({ status: 'error', message });
    });
    return () => controller.abort();
  }, [request, attempt]);
  return { state, retry: () => setAttempt(value => value + 1) };
}
