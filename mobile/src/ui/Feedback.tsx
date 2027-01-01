import { useLocale } from './Locale';
import { Pressable, StyleSheet, Text } from 'react-native';
import { FadeSlideIn, ShimmerList } from './Motion';
import { themed } from './theme';

export function Feedback({ message, retry }: { message?: string; retry?: () => void }) {
  const styles = useStyles();
  const { t } = useLocale();
  return (
    <FadeSlideIn duration={280} distance={10} style={styles.card}>
      {message ? (
        <Text accessibilityLiveRegion="polite" style={styles.text}>{t(message)}</Text>
      ) : (
        <>
          <ShimmerList count={2} />
          <Text accessibilityLiveRegion="polite" style={styles.text}>{t('loading')}</Text>
        </>
      )}
      {retry ? (
        <Pressable accessibilityRole="button" onPress={retry} style={styles.button}>
          <Text style={styles.action}>{t('retry')}</Text>
        </Pressable>
      ) : null}
    </FadeSlideIn>
  );
}

const useStyles = themed(colors => StyleSheet.create({
  card: {
    gap: 12,
    alignItems: 'flex-start',
    backgroundColor: colors.white,
    borderWidth: 1,
    borderColor: colors.line,
    padding: 18,
    borderRadius: 20,
    shadowColor: '#000',
    shadowOpacity: 0.05,
    shadowRadius: 10,
    shadowOffset: { width: 0, height: 3 },
    elevation: 2,
  },
  text: { color: colors.muted, fontSize: 14, lineHeight: 21 },
  button: {
    minHeight: 44,
    justifyContent: 'center',
    paddingHorizontal: 14,
    borderRadius: 12,
    backgroundColor: colors.pale,
  },
  action: { color: colors.green, fontWeight: '700' },
}));
