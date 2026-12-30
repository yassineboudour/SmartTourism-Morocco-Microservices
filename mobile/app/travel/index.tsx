import { useLocale } from '../../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { travelSections } from '../../src/services/travel';
import { Heading, Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';

export default function TravelHome() {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  return <Screen top={false}>
    <Heading eyebrow={t('officialServices')} title={t('travelHeading')}
      subtitle={t('directoryIntro')} />
    <View style={styles.warning}>
      <Ionicons name="time-outline" size={23} color={colors.copper} />
      <Text style={styles.warningText}>{t('archiveWarning')}</Text>
    </View>
    {travelSections.map(section => <Link key={section.kind} href={`/travel/${section.kind}`} asChild>
      <Pressable accessibilityRole="link" style={styles.card}>
        <View style={styles.icon}><Ionicons name={section.icon} size={25} color={colors.brandMarkIcon} /></View>
        <View style={styles.flex}><Text style={styles.title}>{t(section.kind)}</Text><Text style={styles.copy}>{t({ hotels:'hotelInfo', agencies:'agencyInfo', guides:'guideInfo', statistics:'statInfo' }[section.kind])}</Text></View>
        <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={20} color={colors.green} />
      </Pressable>
    </Link>)}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  warning: { flexDirection: 'row', gap: 12, padding: 16, borderRadius: 18, backgroundColor: colors.warningBg },
  warningText: { flex: 1, color: colors.ink, lineHeight: 21 },
  card: { flexDirection: 'row', alignItems: 'center', gap: 13, padding: 16, borderRadius: 20,
    borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  icon: { width: 46, height: 46, borderRadius: 15, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.green },
  flex: { flex: 1, gap: 4 }, title: { fontFamily: editorial, fontSize: 21, color: colors.ink },
  copy: { color: colors.muted, lineHeight: 20 },
}));
