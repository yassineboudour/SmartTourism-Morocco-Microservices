import { useLocale } from '../../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Text, StyleSheet, Pressable } from 'react-native';
import { Link } from 'expo-router';
import { api, loadDiscovery } from '../../src/services/api';
import { healthSummary } from '../../src/services/health';
import { useRequest } from '../../src/services/useRequest';
import { useSession } from '../../src/services/SessionProvider';
import { Feedback } from '../../src/ui/Feedback';
import { Screen } from '../../src/ui/Screen';
import { CategoryCards, HeroSection, HomeHeader, QuickActions, SearchBar,
  SectionTitle, TouristPlaceCard } from '../../src/ui/HomeCards';
import { useColors, themed } from '../../src/ui/theme';

export default function Home() {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  const { state: session } = useSession();
  const discovery = useRequest(loadDiscovery);
  const health = useRequest(api.health);
  const refresh = () => { discovery.retry(); health.retry(); };
  const { state } = discovery;

  return <Screen refresh={{ active: state.status === 'loading', run: refresh }}>
    <HomeHeader name={session.status === 'authenticated' ? session.user.display_name : undefined} />
    <HeroSection />
    <SearchBar />
    <SectionTitle>{t('browseBy')}</SectionTitle>
    <CategoryCards />
    <SectionTitle>{t('discover')}</SectionTitle>
    {state.status === 'loading' ? <Feedback /> : null}
    {state.status === 'error' ? <Feedback message={t('placesDown')} retry={refresh} /> : null}
    {state.status === 'loaded' && !state.data.length ? <Feedback message={t('noPlaces')} /> : null}
    {state.status === 'loaded' ? state.data.map((place, index) => <TouristPlaceCard key={place.place_id} place={place} index={index} />) : null}
    <SectionTitle>{t('quick')}</SectionTitle>
    <QuickActions />
    <Link href="/favorites" asChild>
      <Pressable accessibilityRole="link" style={styles.favorites}>
        <Ionicons name="bookmark-outline" size={18} color={colors.green} />
        <Text style={styles.link}>{t('saved')}</Text>
        <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={16} color={colors.green} />
      </Pressable>
    </Link>
    {health.state.status === 'error' && state.status !== 'error' ?
      <Feedback message={t('serviceDown')} retry={refresh} /> : null}
    {health.state.status === 'loaded' && healthSummary(health.state.data) !== 'healthy' ?
      <Text accessibilityLiveRegion="polite" style={styles.note}>
        {health.state.data.ollama ? t('someDown') : t('askUnavailable')}
      </Text> : null}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  note: { color: colors.muted, fontSize: 13, lineHeight: 20 },
  favorites: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 52, paddingHorizontal: 16, borderRadius: 16, backgroundColor: colors.pale, borderWidth: 1, borderColor: colors.line },
  link: { flex: 1, color: colors.green, fontWeight: '800', fontSize: 15 },
}));
