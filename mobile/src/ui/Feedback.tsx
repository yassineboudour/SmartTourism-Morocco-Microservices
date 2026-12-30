import { useLocale } from './Locale';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { useColors, themed } from './theme';

export function Feedback({ message, retry }: { message?: string; retry?: () => void }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang } = useLocale();
  return (
    <View accessibilityLiveRegion="polite" style={styles.card}>
      {message ? <Text style={styles.text}>{t(message)}</Text> : <>
        <ActivityIndicator color={colors.green} />
        <Text style={styles.text}>{t('loading')}</Text>
      </>}
      {retry ? (
        <Pressable accessibilityRole="button" onPress={retry} style={styles.button}>
          <Text style={styles.action}>{t('retry')}</Text>
        </Pressable>
      ) : null}
    </View>
  );
}

const useStyles = themed(colors => StyleSheet.create({
  card: { gap: 10, alignItems: 'flex-start', backgroundColor: colors.white, borderWidth: 1,
    borderColor: colors.line, padding: 16, borderRadius: 18 },
  text: { color: colors.muted, fontSize: 14, lineHeight: 21 },
  button: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, borderRadius: 12,
    backgroundColor: colors.pale },
  action: { color: colors.green, fontWeight: '700' },
}));
