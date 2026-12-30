export function validateForm(values: { email: string; password: string; name?: string; confirmation?: string }) {
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(values.email.trim())) return 'Saisissez une adresse email valide.';
  if (values.name !== undefined && (values.name.trim().length < 2 || values.name.trim().length > 80)) {
    return 'Le nom doit contenir entre 2 et 80 caractères.';
  }
  // Python/Pydantic count Unicode code points, not JavaScript's UTF-16 units.
  const length = Array.from(values.password).length;
  if (length > 128 || length < (values.name === undefined ? 1 : 12)) {
    return values.name === undefined ? 'Saisissez votre mot de passe.' : 'Utilisez entre 12 et 128 caractères.';
  }
  if (values.confirmation !== undefined && values.confirmation !== values.password) {
    return 'Les mots de passe ne correspondent pas.';
  }
  return null;
}

export function visibleFormError(attempted: boolean, issue: string | null, serverError: string | null) {
  return (attempted ? issue : null) ?? serverError;
}

export async function submitRegistration(
  values: { name: string; email: string; password: string; confirmation: string },
  register: (name: string, email: string, password: string) => Promise<void>,
  navigate: (path: '/login') => void,
) {
  const issue = validateForm(values);
  if (issue) return issue;
  await register(values.name.trim(), values.email.trim(), values.password);
  navigate('/login');
  return null;
}

export function sessionDestination(status: string) {
  return status === 'authenticated' || status === 'guest' ? '/(tabs)' : '/welcome';
}
