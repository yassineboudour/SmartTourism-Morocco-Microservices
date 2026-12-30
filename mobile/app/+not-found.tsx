import { useLocale } from '../src/ui/Locale';
import { Link, Stack } from 'expo-router';
import { Pressable, StyleSheet, Text } from 'react-native';
import { Screen } from '../src/ui/Screen';
import { editorial, themed } from '../src/ui/theme';

export default function NotFound() {
  const styles = useStyles();
  const { t, lang } = useLocale();
  return <Screen><Stack.Screen options={{ title: t('notFound') }} />
    <Text accessibilityRole="header" style={styles.title}>{t('missingPage')}</Text>
    <Text style={styles.copy}>{t('continueHome')}</Text>
    <Link href="/" asChild><Pressable accessibilityRole="link" style={styles.button}>
      <Text style={styles.buttonText}>{t('homeLink')}</Text></Pressable></Link>
  </Screen>;
}
const useStyles = themed(colors => StyleSheet.create({ title:{fontFamily:editorial,fontSize:32,color:colors.ink},
  copy:{color:colors.muted,lineHeight:22},button:{minHeight:48,justifyContent:'center',alignItems:'center',borderRadius:14,backgroundColor:colors.green},
  buttonText:{color:colors.white,fontWeight:'800'} }));
