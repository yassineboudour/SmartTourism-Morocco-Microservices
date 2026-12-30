import { useLocale } from '../../src/ui/Locale';
import { PlacePhoto } from "../../src/ui/PlacePhoto";
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert, Linking, Pressable, Share, StyleSheet, Text, View } from 'react-native';
import { mapHref } from '../../src/services/geo';
import { favorites, loadPublicPlace, toggleFavorite } from '../../src/services/offlinePlaces';
import { useRequest } from '../../src/services/useRequest';
import { Feedback } from '../../src/ui/Feedback';
import { Heading, Screen } from '../../src/ui/Screen';
import { themed } from '../../src/ui/theme';
import { descriptionText, mapLink, mapPoint, placeId } from '../../src/services/catalogue';

export default function Place() {
  const { t } = useLocale();
  const { id } = useLocalSearchParams<{ id: string }>();
  const pid = placeId(id);
  if (pid === null) {
    return <Screen top={false}><Feedback message={t('badPlace')} /></Screen>;
  }
  return <PlaceContent key={pid} pid={pid} />;
}

function PlaceContent({ pid }: { pid: number }) {
  const styles = useStyles();
  const { t, lang } = useLocale();
  const router = useRouter();
  const load = useCallback((signal: AbortSignal) => loadPublicPlace(pid, signal), [pid]);
  const { state, retry } = useRequest(load);
  const [favorite, setFavorite] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => { let active = true; favorites().then(items => {
    if (active) setFavorite(items.some(item => item.place.place_id === pid));
  }).catch(() => undefined); return () => { active = false; }; }, [pid]);
  if (state.status !== 'loaded') {
    return <Screen top={false}>
      <Feedback message={state.status === 'error' ? state.message : undefined}
        retry={state.status === 'error' ? retry : undefined} />
    </Screen>;
  }
  const { place, cachedAt } = state.data;
  const point = mapPoint(place.latitude, place.longitude);
  const location = [place.city, place.region].filter(Boolean).join(' · ');
  const map = point ? mapLink(point) : null;
  async function open(url: string) {
    try { await Linking.openURL(url); }
    catch { Alert.alert(t('linkUnavailable'), t('badLink')); }
  }
  async function share() {
    try {
      await Share.share({ title: place.name, message: [place.name, t(place.category), location, map]
        .filter(Boolean).join('\n') });
    } catch { Alert.alert(t('sharingUnavailable'), t('tryAgain')); }
  }
  return (
    <Screen top={false}>
      <Heading eyebrow={t(place.category).toLocaleUpperCase(lang)} title={place.name} subtitle={location || undefined} />
      <PlacePhoto id={pid} name={place.name} />
      {cachedAt ? <Text style={styles.label}>{t('cached')} {new Date(cachedAt).toLocaleDateString(lang)}</Text> : null}
      <Pressable accessibilityRole="button" disabled={saving} accessibilityState={{ disabled: saving, selected: favorite }} style={styles.action}
        onPress={async () => { setSaving(true); try { setFavorite(await toggleFavorite(place)); }
          catch { Alert.alert(t('favoritesUnavailable'), t('favoritesStorageError')); } finally { setSaving(false); } }}>
        <Text style={styles.actionLabel}>{favorite ? t('removeFavorite') : t('addFavorite')}</Text></Pressable>
      <View style={styles.card}>
        {place.description_type === 'generated_factual' ? <Text style={styles.label}>{t('catalogueOnly')}</Text> : null}
        <Text style={styles.description}>{place.description ? descriptionText(place.description) : t('incomplete')}</Text>
        {place.quality_flags.includes('obsolete_osm_reference') ? (
          <Text style={styles.label}>{t('osmCheck')}</Text>
        ) : null}
      </View>
      <View style={styles.card}>
        <Text accessibilityRole="header" style={styles.label}>{t('location')}</Text>
        <Text style={styles.description}>{point ? `${point.latitude.toFixed(5)}, ${point.longitude.toFixed(5)}`
          : t('coordinatesUnavailable')}</Text>
        {point && <Pressable accessibilityRole="button" onPress={() => router.navigate(mapHref(place.place_id))}
          style={styles.action}><Text style={styles.actionLabel}>{t('internalMap')}</Text></Pressable>}
        {map && <Pressable accessibilityRole="link" onPress={() => void open(map)} style={styles.action}>
          <Text style={styles.actionLabel}>{t('openMap')}</Text>
        </Pressable>}
        <Pressable accessibilityRole="button" onPress={() => void share()} style={styles.action}>
          <Text style={styles.actionLabel}>{t('share')}</Text>
        </Pressable>
      </View>
      {place.reviewed_context && place.reviewed_context.url.startsWith('https://www.arbalou.org/') ?
        <View style={styles.card}>
          <Text style={styles.description}>{place.reviewed_context.context[lang]}</Text>
          <Pressable accessibilityRole="link" onPress={() => void open(place.reviewed_context!.url)} style={styles.action}>
            <Text style={styles.actionLabel}>{place.reviewed_context.title} · {place.reviewed_context.reviewed}</Text>
          </Pressable>
        </View> : null}
      {place.osm_observation?.facts?.length && /^https:\/\/www\.openstreetmap\.org\/(node|way|relation)\/[1-9]\d*$/.test(place.osm_observation.url) ?
        <View style={styles.card}>
          <Text style={styles.label}>{t('osmDate')} {place.osm_observation.extracted}</Text>
          {place.osm_observation.facts.map(fact => <Text key={fact.key} style={styles.description}>
            {t(fact.key)} · {t(fact.value)}
          </Text>)}
          <Text style={styles.label}>{t('verify')}</Text>
          <Pressable accessibilityRole="link" onPress={() => void open(place.osm_observation!.url)} style={styles.action}>
            <Text style={styles.actionLabel}>© OpenStreetMap contributors · ODbL 1.0</Text>
          </Pressable>
        </View> : null}
      {place.sources.some(source => /^https?:\/\//i.test(source.url ?? '')) ? <View style={styles.card}>
        <Text accessibilityRole="header" style={styles.label}>{t('sources')}</Text>
        {[...new Set(place.sources.flatMap(source => source.url && /^https?:\/\//i.test(source.url)
          ? [source.url] : []))].map(url =>
          <Pressable key={url} accessibilityRole="link" onPress={() => void open(url)} style={styles.action}>
            <Text style={styles.actionLabel} numberOfLines={2}>{url}</Text>
          </Pressable>)}
      </View> : null}
      <Pressable accessibilityRole="button" style={styles.action}
        onPress={() => router.canGoBack() ? router.back() : router.navigate('/explore')}>
        <Text style={styles.actionLabel}>{t('goBack')}</Text>
      </Pressable>
    </Screen>
  );
}

const useStyles = themed(colors => StyleSheet.create({
  card: { backgroundColor: colors.white, borderRadius: 20, borderColor: colors.line, borderWidth: 1, padding: 18, gap: 10 },
  label: { color: colors.copper, fontWeight: '800', fontSize: 13 },
  description: { color: colors.ink, fontSize: 16, lineHeight: 25 },
  action: { minHeight: 44, borderRadius: 12, backgroundColor: colors.pale, paddingHorizontal: 12,
    paddingVertical: 8, justifyContent: 'center' },
  actionLabel: { color: colors.green, fontWeight: '800' },
}));
