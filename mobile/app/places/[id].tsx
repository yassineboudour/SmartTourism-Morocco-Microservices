import { useLocale } from '../../src/ui/Locale';
import { PlacePhoto } from '../../src/ui/PlacePhoto';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Alert, Linking, Pressable, Share, StyleSheet, Text, View } from 'react-native';
import { mapHref } from '../../src/services/geo';
import { favorites, loadPublicPlace, toggleFavorite } from '../../src/services/offlinePlaces';
import { useRequest } from '../../src/services/useRequest';
import { Feedback } from '../../src/ui/Feedback';
import { AnimatedBadge, FadeSlideIn, GlassCard, ScalePressable } from '../../src/ui/Motion';
import { Heading, Screen } from '../../src/ui/Screen';
import { useColors, themed } from '../../src/ui/theme';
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
  const colors = useColors();
  const styles = useStyles();
  const { t, lang } = useLocale();
  const router = useRouter();
  const load = useCallback((signal: AbortSignal) => loadPublicPlace(pid, signal), [pid]);
  const { state, retry } = useRequest(load);
  const [favorite, setFavorite] = useState(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    let active = true;
    favorites().then(items => {
      if (active) setFavorite(items.some(item => item.place.place_id === pid));
    }).catch(() => undefined);
    return () => { active = false; };
  }, [pid]);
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
      await Share.share({
        title: place.name,
        message: [place.name, t(place.category), location, map].filter(Boolean).join('\n'),
      });
    } catch { Alert.alert(t('sharingUnavailable'), t('tryAgain')); }
  }
  return (
    <Screen top={false}>
      <FadeSlideIn delay={0} distance={10}>
        <Heading eyebrow={t(place.category).toLocaleUpperCase(lang)} title={place.name} subtitle={location || undefined} />
      </FadeSlideIn>
      <FadeSlideIn delay={60} distance={14} style={styles.photoWrap}>
        <PlacePhoto id={pid} name={place.name} />
      </FadeSlideIn>
      <FadeSlideIn delay={100} distance={10} style={styles.metaRow}>
        <AnimatedBadge label={t(place.category)} tone="pale" />
        {place.city ? <AnimatedBadge label={place.city} tone="warning" /> : null}
        {cachedAt ? <AnimatedBadge label={`${t('cached')} ${new Date(cachedAt).toLocaleDateString(lang)}`} tone="warning" /> : null}
      </FadeSlideIn>
      <ScalePressable
        accessibilityRole="button"
        disabled={saving}
        accessibilityState={{ disabled: saving, selected: favorite }}
        style={[styles.favAction, favorite && styles.favActionActive]}
        onPress={async () => {
          setSaving(true);
          try { setFavorite(await toggleFavorite(place)); }
          catch { Alert.alert(t('favoritesUnavailable'), t('favoritesStorageError')); }
          finally { setSaving(false); }
        }}
      >
        <Ionicons name={favorite ? 'bookmark' : 'bookmark-outline'} size={18} color={favorite ? colors.white : colors.green} />
        <Text style={favorite ? styles.favLabelActive : styles.actionLabel}>{favorite ? t('removeFavorite') : t('addFavorite')}</Text>
      </ScalePressable>
      <FadeSlideIn delay={140} distance={12}>
        <GlassCard style={styles.card}>
          {place.description_type === 'generated_factual' ? (
            <View style={styles.labelRow}>
              <Ionicons name="document-text-outline" size={15} color={colors.copper} />
              <Text style={styles.label}>{t('catalogueOnly')}</Text>
            </View>
          ) : null}
          <Text style={styles.description}>{place.description ? descriptionText(place.description) : t('incomplete')}</Text>
          {place.quality_flags.includes('obsolete_osm_reference') ? (
            <View style={styles.noticePill}>
              <Ionicons name="warning-outline" size={14} color={colors.copper} />
              <Text style={styles.label}>{t('osmCheck')}</Text>
            </View>
          ) : null}
        </GlassCard>
      </FadeSlideIn>
      <FadeSlideIn delay={180} distance={12}>
        <GlassCard style={styles.card}>
          <View style={styles.labelRow}>
            <Ionicons name="location-outline" size={16} color={colors.copper} />
            <Text accessibilityRole="header" style={styles.label}>{t('location')}</Text>
          </View>
          <Text style={styles.description}>{point ? `${point.latitude.toFixed(5)}, ${point.longitude.toFixed(5)}`
            : t('coordinatesUnavailable')}</Text>
          {point && <ScalePressable accessibilityRole="button" onPress={() => router.navigate(mapHref(place.place_id))}
            style={styles.action}>
            <Ionicons name="map-outline" size={17} color={colors.green} />
            <Text style={styles.actionLabel}>{t('internalMap')}</Text>
          </ScalePressable>}
          {map && <ScalePressable accessibilityRole="link" onPress={() => void open(map)} style={styles.action}>
            <Ionicons name="open-outline" size={17} color={colors.green} />
            <Text style={styles.actionLabel}>{t('openMap')}</Text>
          </ScalePressable>}
          <ScalePressable accessibilityRole="button" onPress={() => void share()} style={styles.action}>
            <Ionicons name="share-social-outline" size={17} color={colors.green} />
            <Text style={styles.actionLabel}>{t('share')}</Text>
          </ScalePressable>
        </GlassCard>
      </FadeSlideIn>
      {place.reviewed_context && place.reviewed_context.url.startsWith('https://www.arbalou.org/') ?
        <FadeSlideIn delay={210} distance={12}>
          <GlassCard style={styles.card}>
            <Text style={styles.description}>{place.reviewed_context.context[lang]}</Text>
            <Pressable accessibilityRole="link" onPress={() => void open(place.reviewed_context!.url)} style={styles.action}>
              <Ionicons name="link-outline" size={16} color={colors.green} />
              <Text style={styles.actionLabel}>{place.reviewed_context.title} · {place.reviewed_context.reviewed}</Text>
            </Pressable>
          </GlassCard>
        </FadeSlideIn> : null}
      {place.osm_observation?.facts?.length && /^https:\/\/www\.openstreetmap\.org\/(node|way|relation)\/[1-9]\d*$/.test(place.osm_observation.url) ?
        <FadeSlideIn delay={230} distance={12}>
          <GlassCard style={styles.card}>
            <Text style={styles.label}>{t('osmDate')} {place.osm_observation.extracted}</Text>
            {place.osm_observation.facts.map(fact => <Text key={fact.key} style={styles.description}>
              {t(fact.key)} · {t(fact.value)}
            </Text>)}
            <Text style={styles.label}>{t('verify')}</Text>
            <Pressable accessibilityRole="link" onPress={() => void open(place.osm_observation!.url)} style={styles.action}>
              <Ionicons name="globe-outline" size={16} color={colors.green} />
              <Text style={styles.actionLabel}>© OpenStreetMap contributors · ODbL 1.0</Text>
            </Pressable>
          </GlassCard>
        </FadeSlideIn> : null}
      {place.sources.some(source => /^https?:\/\//i.test(source.url ?? '')) ?
        <FadeSlideIn delay={250} distance={12}>
          <GlassCard style={styles.card}>
            <View style={styles.labelRow}>
              <Ionicons name="library-outline" size={15} color={colors.copper} />
              <Text accessibilityRole="header" style={styles.label}>{t('sources')}</Text>
            </View>
            {[...new Set(place.sources.flatMap(source => source.url && /^https?:\/\//i.test(source.url)
              ? [source.url] : []))].map(url =>
              <Pressable key={url} accessibilityRole="link" onPress={() => void open(url)} style={styles.action}>
                <Ionicons name="open-outline" size={16} color={colors.green} />
                <Text style={styles.actionLabel} numberOfLines={2}>{url}</Text>
              </Pressable>)}
          </GlassCard>
        </FadeSlideIn> : null}
      <ScalePressable accessibilityRole="button" style={styles.action}
        onPress={() => router.canGoBack() ? router.back() : router.navigate('/explore')}>
        <Ionicons name="arrow-back-outline" size={17} color={colors.green} />
        <Text style={styles.actionLabel}>{t('goBack')}</Text>
      </ScalePressable>
    </Screen>
  );
}

const useStyles = themed(colors => StyleSheet.create({
  photoWrap: { borderRadius: 22, overflow: 'hidden', elevation: 4, shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 12, shadowOffset: { width: 0, height: 5 } },
  metaRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  card: { gap: 10 },
  labelRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  label: { color: colors.copper, fontWeight: '800', fontSize: 13 },
  noticePill: { flexDirection: 'row', alignItems: 'center', gap: 6, padding: 10, borderRadius: 12, backgroundColor: colors.warningBg },
  description: { color: colors.ink, fontSize: 16, lineHeight: 25 },
  favAction: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, minHeight: 50, borderRadius: 16, backgroundColor: colors.pale, borderWidth: 1, borderColor: colors.line, paddingHorizontal: 14 },
  favActionActive: { backgroundColor: colors.green, borderColor: colors.green },
  favLabelActive: { color: colors.white, fontWeight: '800', fontSize: 15 },
  action: { flexDirection: 'row', alignItems: 'center', gap: 8, minHeight: 48, borderRadius: 14, backgroundColor: colors.pale, paddingHorizontal: 14, paddingVertical: 8 },
  actionLabel: { color: colors.green, fontWeight: '800', flexShrink: 1 },
}));
