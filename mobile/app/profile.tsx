import { useLocale } from '../src/ui/Locale';
import { LanguageMenu } from "../src/ui/Locale";
import { Link } from 'expo-router';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSession } from '../src/services/SessionProvider';
import { Heading, Screen } from '../src/ui/Screen';
import { themed } from '../src/ui/theme';

export default function Profile() {
  const styles = useStyles();
  const { t, lang } = useLocale();
  const { state, logout } = useSession();
  const user = state.status === 'authenticated' ? state.user : null;
  return <Screen top={false}>
    <LanguageMenu />
    <Heading eyebrow="SMARTTOURISM MOROCCO" title={user?.display_name ?? t('guest')} />
    <View style={styles.card}>
      {user ? <>
        <Text style={styles.text}>{user.email}</Text>
        <Text style={styles.text}>{t('joined')} {new Date(user.created_at).toLocaleDateString(lang)}</Text>
        <Link href="/history" asChild><Pressable accessibilityRole="link" style={styles.action}><Text style={styles.link}>{t('history')}</Text></Pressable></Link>
        <Pressable accessibilityRole="button" style={styles.action} onPress={() => void logout()
          .then(ok => { if (!ok) Alert.alert(t('localClear'), t('revocation')); })
          .catch(() => Alert.alert(t('storage'), t('unlock')))}>
          <Text style={styles.link}>{t('logout')}</Text>
        </Pressable>
      </> : <>
        <Text style={styles.text}>{t('guestAccess')}</Text>
        <Link href="/login" asChild><Pressable accessibilityRole="link" style={styles.action}><Text style={styles.link}>{t('signInLink')}</Text></Pressable></Link>
        <Link href="/register" asChild><Pressable accessibilityRole="link" style={styles.action}><Text style={styles.link}>{t('newAccount')}</Text></Pressable></Link>
      </>}
    </View>
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  card: { backgroundColor: colors.white, padding: 18, borderRadius: 20, borderColor: colors.line, borderWidth: 1, gap: 13 },
  text: { color: colors.muted, fontSize: 15, lineHeight: 22 },
  link: { color: colors.green, fontWeight: '800', paddingVertical: 10 },
  action: { minHeight: 44, justifyContent: 'center' },
}));
