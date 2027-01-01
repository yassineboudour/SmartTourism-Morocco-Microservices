import { useLocale } from '../../src/ui/Locale';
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
import { themed } from '../../src/ui/theme';

export default function Home() {
  const styles = useStyles();
  const { t } = useLocale();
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
    <Link href="/favorites" asChild><Pressable accessibilityRole="link" style={styles.favorites}><Text style={styles.link}>{t('saved')}</Text></Pressable></Link>
    {health.state.status === 'error' && state.status !== 'error' ?
      <Feedback message={t('serviceDown')} retry={refresh} /> : null}
    {health.state.status === 'loaded' && healthSummary(health.state.data) !== 'healthy' ?
      <Text accessibilityLiveRegion="polite" style={styles.note}>
        {health.state.data.ollama ? t('someDown') : t('askUnavailable')}
      </Text> : null}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({ note: { color: colors.muted, fontSize: 14, lineHeight: 21 },
  favorites: { minHeight: 44, justifyContent: 'center', padding: 12, borderRadius: 12, backgroundColor: colors.pale },
  link: { color: colors.green, fontWeight: '800' } }));
