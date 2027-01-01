import { useLocale, LanguageMenu } from '../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSession } from '../src/services/SessionProvider';
import { FadeSlideIn, GlassCard, ScalePressable } from '../src/ui/Motion';
import { Heading, Screen } from '../src/ui/Screen';
import { useColors, themed } from '../src/ui/theme';

export default function Profile() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const { state, logout } = useSession();
  const user = state.status === 'authenticated' ? state.user : null;
  return <Screen top={false}>
    <FadeSlideIn delay={0} distance={10}>
      <GlassCard elevated={false}>
        <LanguageMenu />
      </GlassCard>
    </FadeSlideIn>
    <FadeSlideIn delay={60} distance={12}>
      <Heading eyebrow="SMARTTOURISM MOROCCO" title={user?.display_name ?? t('guest')} />
    </FadeSlideIn>
    <FadeSlideIn delay={120} distance={14}>
      <GlassCard style={styles.card}>
        {user ? <>
          <View style={styles.infoRow}>
            <Ionicons name="mail-outline" size={18} color={colors.copper} />
            <Text style={styles.text}>{user.email}</Text>
          </View>
          <View style={styles.infoRow}>
            <Ionicons name="calendar-outline" size={18} color={colors.copper} />
            <Text style={styles.text}>{t('joined')} {new Date(user.created_at).toLocaleDateString(lang)}</Text>
          </View>
          <Link href="/history" asChild>
            <Pressable accessibilityRole="link" style={styles.action}>
              <Ionicons name="time-outline" size={18} color={colors.green} />
              <Text style={styles.link}>{t('history')}</Text>
              <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={16} color={colors.green} />
            </Pressable>
          </Link>
          <ScalePressable accessibilityRole="button" style={styles.logoutAction} onPress={() => void logout()
            .then(ok => { if (!ok) Alert.alert(t('localClear'), t('revocation')); })
            .catch(() => Alert.alert(t('storage'), t('unlock')))}>
            <Ionicons name="log-out-outline" size={18} color={colors.copper} />
            <Text style={styles.logoutText}>{t('logout')}</Text>
          </ScalePressable>
        </> : <>
          <Text style={styles.text}>{t('guestAccess')}</Text>
          <Link href="/login" asChild>
            <Pressable accessibilityRole="link" style={styles.primaryAction}>
              <Ionicons name="log-in-outline" size={18} color={colors.white} />
              <Text style={styles.primaryText}>{t('signInLink')}</Text>
            </Pressable>
          </Link>
          <Link href="/register" asChild>
            <Pressable accessibilityRole="link" style={styles.action}>
              <Ionicons name="person-add-outline" size={18} color={colors.green} />
              <Text style={styles.link}>{t('newAccount')}</Text>
              <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={16} color={colors.green} />
            </Pressable>
          </Link>
        </>}
      </GlassCard>
    </FadeSlideIn>
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  card: { gap: 12 },
  infoRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  text: { color: colors.muted, fontSize: 15, lineHeight: 22, flexShrink: 1 },
  primaryAction: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, minHeight: 50, borderRadius: 16, backgroundColor: colors.green },
  primaryText: { color: colors.white, fontWeight: '800', fontSize: 15 },
  action: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 48, borderRadius: 14, backgroundColor: colors.pale, paddingHorizontal: 14 },
  link: { flex: 1, color: colors.green, fontWeight: '800' },
  logoutAction: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, minHeight: 48, borderRadius: 14, backgroundColor: colors.warningBg, paddingHorizontal: 14 },
  logoutText: { color: colors.copper, fontWeight: '800' },
}));
