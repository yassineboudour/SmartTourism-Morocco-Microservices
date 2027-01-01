import { useLocale } from '../../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { travelSections } from '../../src/services/travel';
import { FadeSlideIn } from '../../src/ui/Motion';
import { Heading, Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';

export default function TravelHome() {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  return <Screen top={false}>
    <FadeSlideIn delay={0} distance={10}>
      <Heading eyebrow={t('officialServices')} title={t('travelHeading')} subtitle={t('directoryIntro')} />
    </FadeSlideIn>
    <FadeSlideIn delay={60} distance={12} style={styles.warning}>
      <Ionicons name="time-outline" size={23} color={colors.copper} />
      <Text style={styles.warningText}>{t('archiveWarning')}</Text>
    </FadeSlideIn>
    {travelSections.map((section, idx) => (
      <FadeSlideIn key={section.kind} delay={Math.min(100 + idx * 55, 320)} distance={14}>
        <Link href={`/travel/${section.kind}`} asChild>
          <Pressable accessibilityRole="link" style={styles.card}>
            <View style={styles.icon}><Ionicons name={section.icon} size={24} color={colors.brandMarkIcon} /></View>
            <View style={styles.flex}>
              <Text style={styles.title}>{t(section.kind)}</Text>
              <Text style={styles.copy}>{t({ hotels: 'hotelInfo', agencies: 'agencyInfo', guides: 'guideInfo', statistics: 'statInfo' }[section.kind])}</Text>
            </View>
            <View style={styles.chevronCircle}>
              <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={17} color={colors.green} />
            </View>
          </Pressable>
        </Link>
      </FadeSlideIn>
    ))}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  warning: { flexDirection: 'row', gap: 12, padding: 16, borderRadius: 20, backgroundColor: colors.warningBg, borderWidth: 1, borderColor: colors.line },
  warningText: { flex: 1, color: colors.ink, lineHeight: 21 },
  card: { flexDirection: 'row', alignItems: 'center', gap: 14, padding: 16, borderRadius: 22,
    borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white,
    elevation: 3, shadowColor: '#000', shadowOpacity: 0.06, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  icon: { width: 48, height: 48, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.green },
  flex: { flex: 1, gap: 4 },
  title: { fontFamily: editorial, fontSize: 21, color: colors.ink },
  copy: { color: colors.muted, lineHeight: 20, fontSize: 13 },
  chevronCircle: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.pale, alignItems: 'center', justifyContent: 'center' },
}));
