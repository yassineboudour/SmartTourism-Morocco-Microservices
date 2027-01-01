import { LanguageMenu, useLocale } from '../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link, Redirect } from 'expo-router';
import { Alert, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSession } from '../src/services/SessionProvider';
import { Feedback } from '../src/ui/Feedback';
import { FadeSlideIn } from '../src/ui/Motion';
import { Heading, Screen } from '../src/ui/Screen';
import { useColors, themed } from '../src/ui/theme';

export default function Welcome() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang } = useLocale();
  const { state, guest, restore, logout } = useSession();
  if (state.status === 'guest') return <Redirect href="/(tabs)" />;
  async function enterGuest() {
    if (state.status === 'offline') {
      try {
        if (!await logout()) Alert.alert(t('localClear'), t('revocation'));
      } catch {
        Alert.alert(t('storage'), t('unlock'));
        return;
      }
    }
    guest();
  }
  return <Screen>
    <FadeSlideIn delay={0} distance={10}><LanguageMenu /></FadeSlideIn>
    <FadeSlideIn delay={70} distance={18}>
      <View style={styles.mark}><Ionicons name="compass-outline" color={colors.brandMarkIcon} size={36} /></View>
    </FadeSlideIn>
    <FadeSlideIn delay={140} distance={18}>
      <Heading eyebrow={t('guide')} title="SmartTourism Morocco" subtitle={t('intro')} />
    </FadeSlideIn>
    <FadeSlideIn delay={220} distance={18} style={{ gap: 12 }}>
      {state.status === 'offline' ? <Feedback message={t('offline')} retry={() => void restore()} /> : Platform.OS !== 'web' ? <>
        <Link href="/login" asChild><Pressable accessibilityRole="link" style={styles.primary}><Text style={styles.label}>{t('login')}</Text></Pressable></Link>
        <Link href="/register" asChild><Pressable accessibilityRole="link" style={styles.secondary}><Text style={styles.text}>{t('newAccount')}</Text></Pressable></Link>
      </> : null}
      <Pressable accessibilityRole="button" style={styles.secondary} onPress={() => void enterGuest()}>
        <Text style={styles.text}>{t('guestContinue')}</Text>
      </Pressable>
    </FadeSlideIn>
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  mark: { width: 72, height: 72, borderRadius: 24, backgroundColor: colors.green,
    alignItems: 'center', justifyContent: 'center', marginTop: 20 },
  primary: { minHeight: 50, borderRadius: 16, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center' },
  secondary: { minHeight: 48, borderRadius: 16, backgroundColor: colors.white, borderWidth: 1,
    borderColor: colors.line, alignItems: 'center', justifyContent: 'center' },
  label: { color: colors.white, fontWeight: '800' },
  text: { color: colors.green, fontWeight: '700' },
}));
