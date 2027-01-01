import { LanguageMenu, useLocale } from '../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link, Redirect } from 'expo-router';
import { Alert, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSession } from '../src/services/SessionProvider';
import { Feedback } from '../src/ui/Feedback';
import { FadeSlideIn, GlassCard, ScalePressable } from '../src/ui/Motion';
import { Heading, Screen } from '../src/ui/Screen';
import { useColors, themed } from '../src/ui/theme';

export default function Welcome() {
  const colors = useColors();
  const styles = useStyles();
  const { t } = useLocale();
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
    <FadeSlideIn delay={0} distance={10}>
      <GlassCard elevated={false}><LanguageMenu /></GlassCard>
    </FadeSlideIn>
    <FadeSlideIn delay={70} distance={18}>
      <View style={styles.mark}><Ionicons name="compass-outline" color={colors.brandMarkIcon} size={38} /></View>
    </FadeSlideIn>
    <FadeSlideIn delay={140} distance={18}>
      <Heading eyebrow={t('guide')} title="SmartTourism Morocco" subtitle={t('intro')} />
    </FadeSlideIn>
    <FadeSlideIn delay={220} distance={18} style={{ gap: 12 }}>
      {state.status === 'offline' ? <Feedback message={t('offline')} retry={() => void restore()} /> : Platform.OS !== 'web' ? <>
        <Link href="/login" asChild>
          <Pressable accessibilityRole="link" style={styles.primary}>
            <Ionicons name="log-in-outline" size={18} color={colors.white} />
            <Text style={styles.label}>{t('login')}</Text>
          </Pressable>
        </Link>
        <Link href="/register" asChild>
          <Pressable accessibilityRole="link" style={styles.secondary}>
            <Ionicons name="person-add-outline" size={18} color={colors.green} />
            <Text style={styles.text}>{t('newAccount')}</Text>
          </Pressable>
        </Link>
      </> : null}
      <ScalePressable accessibilityRole="button" style={styles.secondary} onPress={() => void enterGuest()}>
        <Ionicons name="compass-outline" size={18} color={colors.green} />
        <Text style={styles.text}>{t('guestContinue')}</Text>
      </ScalePressable>
    </FadeSlideIn>
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  mark: { width: 76, height: 76, borderRadius: 26, backgroundColor: colors.green,
    alignItems: 'center', justifyContent: 'center', marginTop: 18,
    elevation: 6, shadowColor: '#000', shadowOpacity: 0.18, shadowRadius: 14, shadowOffset: { width: 0, height: 6 } },
  primary: { flexDirection: 'row', gap: 8, minHeight: 52, borderRadius: 16, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center',
    elevation: 4, shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 10, shadowOffset: { width: 0, height: 4 } },
  secondary: { flexDirection: 'row', gap: 8, minHeight: 50, borderRadius: 16, backgroundColor: colors.white, borderWidth: 1,
    borderColor: colors.line, alignItems: 'center', justifyContent: 'center',
    elevation: 1, shadowColor: '#000', shadowOpacity: 0.04, shadowRadius: 6, shadowOffset: { width: 0, height: 2 } },
  label: { color: colors.white, fontWeight: '800', fontSize: 15 },
  text: { color: colors.green, fontWeight: '700', fontSize: 15 },
}));
