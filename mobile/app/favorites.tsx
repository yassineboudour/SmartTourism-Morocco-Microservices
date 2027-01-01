import { useLocale } from '../src/ui/Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { StyleSheet, Text } from 'react-native';
import { favorites } from '../src/services/offlinePlaces';
import { PlaceCard } from '../src/ui/CatalogueCards';
import { Heading, Screen } from '../src/ui/Screen';
import { Feedback } from '../src/ui/Feedback';
import { FadeSlideIn, GlassCard } from '../src/ui/Motion';
import type { PlaceDetail } from '../src/types/api';
import { useColors, themed } from '../src/ui/theme';

export default function Favorites() {
  const colors = useColors();
  const styles = useStyles();
  const { t } = useLocale();
  const [places, setPlaces] = useState<PlaceDetail[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState(false);
  const load = useCallback(async () => {
    try {
      const items = await favorites();
      setPlaces(items.map(item => item.place));
      setError(false);
    } catch {
      setError(true);
    } finally {
      setLoaded(true);
      setRefreshing(false);
    }
  }, []);
  useFocusEffect(useCallback(() => {
    let active = true;
    favorites().then(items => { if (active) { setPlaces(items.map(item => item.place)); setLoaded(true); setError(false); } })
      .catch(() => { if (active) { setLoaded(true); setError(true); } });
    return () => { active = false; };
  }, []));
  const refresh = () => {
    setRefreshing(true);
    void load();
  };
  return <Screen top={false} refresh={{ active: refreshing, run: refresh }}>
    <FadeSlideIn delay={0} distance={10}>
      <Heading eyebrow={t('savedPlaces')} title={t('saved')} subtitle={t('offlineSaved')} />
    </FadeSlideIn>
    {!loaded ? <Feedback /> : error ? <Feedback message={t('noFavorites')} retry={refresh} /> :
      !places.length ? (
        <FadeSlideIn delay={80} distance={12}>
          <GlassCard elevated={false} style={styles.emptyCard}>
            <Ionicons name="bookmark-outline" size={32} color={colors.muted} />
            <Text style={styles.empty}>{t('noSaved')}</Text>
          </GlassCard>
        </FadeSlideIn>
      ) : places.map((place, idx) => (
        <FadeSlideIn key={place.place_id} delay={Math.min(idx * 50, 250)} distance={12}>
          <PlaceCard place={place} />
        </FadeSlideIn>
      ))}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  emptyCard: { alignItems: 'center', gap: 12, paddingVertical: 30 },
  empty: { color: colors.muted, fontSize: 15, lineHeight: 22, textAlign: 'center' },
}));
