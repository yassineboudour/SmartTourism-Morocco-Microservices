import { useLocale } from './Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput } from 'react-native';
import { useSession } from '../services/SessionProvider';
import { submitRegistration, validateForm, visibleFormError } from '../services/authValidation';
import { ApiError } from '../services/http';
import { FadeSlideIn, GlassCard, ScalePressable } from './Motion';
import { Heading, Screen } from './Screen';
import { useColors, themed } from './theme';

export function AuthForm({ registration = false }: { registration?: boolean }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  const session = useSession();
  const router = useRouter();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [visible, setVisible] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [serverError, setServerError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const issue = validateForm({ email, password, ...(registration ? { name, confirmation } : {}) });
  const error = visibleFormError(attempted, issue, serverError);
  const disabled = busy || (attempted && issue !== null);

  function edit(setter: (value: string) => void, value: string) {
    setter(value);
    setServerError(null);
  }

  async function submit() {
    if (lock.current) return;
    setAttempted(true);
    setServerError(null);
    if (issue) return;
    lock.current = true;
    setBusy(true);
    try {
      if (registration) {
        await submitRegistration({ name, email, password, confirmation }, session.register,
          path => router.replace(path));
      } else {
        await session.login(email.trim(), password);
      }
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.status : undefined;
      setServerError(code === 401 ? 'credentials'
        : code === 409 ? 'duplicate'
        : code === 429 ? 'rate'
        : code === 422 ? 'invalid'
        : failure instanceof ApiError && failure.kind === 'config'
          ? 'networkConfig'
          : 'networkError');
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  return <Screen top={false}>
    <FadeSlideIn delay={0} distance={10}>
      <Heading eyebrow="SMARTTOURISM MOROCCO" title={registration ? t('newAccount') : t('login')} />
    </FadeSlideIn>
    <FadeSlideIn delay={80} distance={14}>
      <GlassCard style={styles.card}>
        {registration ? <TextInput accessibilityLabel={t('name')} placeholder={t('name')}
          placeholderTextColor={colors.muted}
          style={[styles.field, { textAlign: isRtl ? 'right' : 'left' }]} value={name} onChangeText={value => edit(setName, value)} editable={!busy} maxLength={80} autoComplete="name" /> : null}
        <TextInput accessibilityLabel={t('email')} placeholder={t('email')}
          placeholderTextColor={colors.muted} style={[styles.field, { textAlign: isRtl ? 'right' : 'left' }]} value={email}
          autoCapitalize="none" keyboardType="email-address" autoCorrect={false} autoComplete="email"
          maxLength={254} onChangeText={value => edit(setEmail, value)} editable={!busy} />
        <TextInput accessibilityLabel={t('password')} placeholder={t('password')}
          placeholderTextColor={colors.muted} style={[styles.field, { textAlign: isRtl ? 'right' : 'left' }]}
          value={password} onChangeText={value => edit(setPassword, value)} editable={!busy} secureTextEntry={!visible}
          autoCapitalize="none" autoComplete={registration ? 'new-password' : 'current-password'} />
        {registration ? <TextInput accessibilityLabel={t('confirmPassword')} placeholder={t('confirmPassword')}
          placeholderTextColor={colors.muted}
          style={[styles.field, { textAlign: isRtl ? 'right' : 'left' }]} value={confirmation} onChangeText={value => edit(setConfirmation, value)} editable={!busy}
          secureTextEntry={!visible} autoCapitalize="none" autoComplete="new-password" /> : null}
        <Pressable accessibilityRole="button" style={styles.toggleRow} onPress={() => setVisible(!visible)}>
          <Ionicons name={visible ? 'eye-off-outline' : 'eye-outline'} size={17} color={colors.green} />
          <Text style={styles.linkText}>{visible ? t('hidePassword') : t('showPassword')}</Text>
        </Pressable>
        {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
        <ScalePressable accessibilityRole="button" accessibilityState={{ disabled, busy }}
          disabled={disabled} onPress={() => void submit()} style={[styles.primary, disabled && styles.disabled]}>
          {busy ? <ActivityIndicator color={colors.white} /> :
            <Text style={styles.label}>{registration ? t('createAccount') : t('signIn')}</Text>}
        </ScalePressable>
        <Pressable accessibilityRole="link" style={styles.link} disabled={busy}
          onPress={() => router.replace(registration ? '/login' : '/register')}>
          <Text style={styles.linkText}>{registration ? t('already') : t('newAccount')}</Text>
        </Pressable>
      </GlassCard>
    </FadeSlideIn>
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  card: { gap: 12 },
  field: { minHeight: 50, borderWidth: 1, borderColor: colors.line, borderRadius: 14,
    paddingHorizontal: 14, color: colors.ink, backgroundColor: colors.canvas, fontSize: 15 },
  primary: { minHeight: 52, borderRadius: 16, backgroundColor: colors.green,
    alignItems: 'center', justifyContent: 'center', elevation: 4, shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 10, shadowOffset: { width: 0, height: 4 } },
  disabled: { opacity: .55 },
  label: { color: colors.white, fontWeight: '800', fontSize: 15 },
  toggleRow: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 44 },
  link: { minHeight: 44, justifyContent: 'center' },
  linkText: { color: colors.green, fontWeight: '700' },
  error: { color: colors.danger, fontWeight: '600' },
}));
