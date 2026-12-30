import { useLocale } from '../src/ui/Locale';
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { StyleSheet, Text } from 'react-native';
import { favorites } from '../src/services/offlinePlaces';
import { PlaceCard } from '../src/ui/CatalogueCards';
import { Heading, Screen } from '../src/ui/Screen';
import { Feedback } from '../src/ui/Feedback';
import type { PlaceDetail } from '../src/types/api';
import { themed } from '../src/ui/theme';

export default function Favorites() {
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
    <Heading eyebrow={t('savedPlaces')} title={t('saved')} subtitle={t('offlineSaved')} />
    {!loaded ? <Feedback /> : error ? <Feedback message={t('noFavorites')} retry={refresh} /> :
      !places.length ? <Text style={styles.empty}>{t('noSaved')}</Text> : places.map(place => <PlaceCard key={place.place_id} place={place} />)}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  empty: { color: colors.muted, fontSize: 15, lineHeight: 22 },
}));
