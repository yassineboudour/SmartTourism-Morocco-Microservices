import { useLocale } from '../../src/ui/Locale';
import { Picker } from '../../src/ui/Picker';
import Ionicons from '@expo/vector-icons/Ionicons';
import * as Location from 'expo-location';
import { Link } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '../../src/services/api';
import { useRequest } from '../../src/services/useRequest';
import type { CatalogueFilters, RecommendationItem } from '../../src/types/api';
import { Feedback } from '../../src/ui/Feedback';
import { AnimatedBadge, FadeSlideIn, ScalePressable } from '../../src/ui/Motion';
import { Heading, Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';

const emptyFilters: CatalogueFilters = { categories: [], cities: [] };

export default function RecommendationsScreen() {
  const colors = useColors();
  const styles = useStyles();
  const { t } = useLocale();
  const filtersRequest = useRequest(api.catalogueFilters);
  const filters = filtersRequest.state.status === 'loaded' ? filtersRequest.state.data : emptyFilters;
  const [categories, setCategories] = useState<string[]>([]), [city, setCity] = useState('Marrakech');
  const [radius, setRadius] = useState(50), [position, setPosition] = useState<{ latitude: number; longitude: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [message, setMessage] = useState(''), [items, setItems] = useState<RecommendationItem[]>([]);
  const [limitations, setLimitations] = useState<string[]>([]), [reference, setReference] = useState('');
  const [status, setStatus] = useState<'idle' | 'loading' | 'error'>('idle');
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    if (filtersRequest.state.status === 'loaded' && filtersRequest.state.data.cities.length && !filtersRequest.state.data.cities.includes(city)) {
      setCity(filtersRequest.state.data.cities[0] ?? '');
    }
  }, [filtersRequest.state, city]);
  useEffect(() => () => active.current?.abort(), []);
  const locate = async () => {
    if (locating) return;
    setLocating(true);
    setMessage('');
    try {
      const permission = await Location.requestForegroundPermissionsAsync();
      if (permission.status !== 'granted') { setPosition(null); setMessage('gpsRejected'); return; }
      const result = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      setPosition({ latitude: result.coords.latitude, longitude: result.coords.longitude });
      setMessage('gpsOnce');
    } catch {
      setPosition(null);
      setMessage('gpsFallback');
    } finally {
      setLocating(false);
    }
  };
  const recommend = async () => {
    active.current?.abort(); const request = new AbortController(); active.current = request; setStatus('loading'); setItems([]);
    try {
      const data = await api.recommendations({ categories, radius_km: radius, limit: 8, diversity: true, ...(position ?? { city }) }, request.signal);
      if (!request.signal.aborted) {
        setItems(data.items);
        setLimitations(data.limitations);
        setReference(data.reference === 'user_coordinates' ? 'currentGps' : 'cityCentre');
        setStatus('idle');
      }
    } catch { if (!request.signal.aborted) setStatus('error'); }
  };
  const toggle = (value: string) => setCategories(current => {
    if (current.includes(value)) return current.filter(item => item !== value);
    if (current.length >= 6) { setMessage('maxInterests'); return current; }
    return [...current, value];
  });
  return <Screen refresh={{ active: status === 'loading', run: () => void recommend() }}>
    <FadeSlideIn delay={0} distance={10}>
      <Heading eyebrow={t('hybrid')} title={t('personal')} subtitle={t('preference')} />
    </FadeSlideIn>
    {filtersRequest.state.status === 'error' ? <Feedback message={t('filtersUnavailable')} retry={filtersRequest.retry} /> : null}
    <Text style={styles.label}>{t('interests')}</Text>
    <View style={styles.wrap}>
      {filters.categories.map(value => <Chip key={value} label={t(value)} selected={categories.includes(value)} press={() => toggle(value)} />)}
    </View>
    {!position ? <Picker aliases={filters.city_aliases} options={filters.cities} value={city} select={setCity} /> : null}
    <Text style={styles.label}>{t('radius')}</Text>
    <View style={styles.wrap}>
      {[20, 50, 100].map(value => <Chip key={value} label={`${value} ${t('kmUnit')}`} selected={radius === value} press={() => setRadius(value)} />)}
    </View>
    <ScalePressable accessibilityRole="button" disabled={locating} accessibilityState={{ disabled: locating, busy: locating }}
      style={StyleSheet.flatten([styles.secondary, locating && styles.disabled])} onPress={() => void locate()}>
      <Ionicons name="locate-outline" size={18} color={colors.green} />
      <Text style={styles.secondaryText}>{locating ? t('locating') : position ? t('locationRefresh') : t('useMyLocation')}</Text>
    </ScalePressable>
    {position ? <Pressable accessibilityRole="button" style={styles.linkButton} onPress={() => { setPosition(null); setMessage(''); }}>
      <Text style={styles.link}>{t('stopGPS')}</Text></Pressable> : null}
    {message ? <Text accessibilityLiveRegion="polite" style={styles.note}>{t(message)}</Text> : null}
    <ScalePressable accessibilityRole="button" disabled={!position && !city} accessibilityState={{ disabled: !position && !city }}
      style={StyleSheet.flatten([styles.primary, !position && !city && styles.disabled])} onPress={() => void recommend()}>
      <Ionicons name="sparkles-outline" size={18} color={colors.white} />
      <Text style={styles.primaryText}>{t('mySuggestions')}</Text>
    </ScalePressable>
    {status === 'loading' ? <Feedback /> : null}
    {status === 'error' ? <Feedback message={t('recsDown')} retry={() => void recommend()} /> : null}
    {status === 'idle' && !items.length ? <Text style={styles.note}>{t('coldStartNote')}</Text> : null}
    {items.map((item, idx) => <Suggestion key={item.place_id} item={item} index={idx} />)}
    {reference ? <Text style={styles.note}>{t('distanceReference')} {t(reference)}.</Text> : null}
    {limitations.map(value => <Text key={value} style={styles.note}>{t('limitationPrefix')} {value}</Text>)}
    {categories.length || position ? <Pressable accessibilityRole="button" style={styles.linkButton} onPress={() => { setCategories([]); setPosition(null); setItems([]); setLimitations([]); setReference(''); }}>
      <Text style={styles.link}>{t('resetPreferences')}</Text></Pressable> : null}
  </Screen>;
}

function Chip({ label, selected, press }: { label: string; selected: boolean; press: () => void }) {
  const styles = useStyles();
  return <ScalePressable activeScale={0.96} accessibilityRole="button" accessibilityState={{ selected }} onPress={press}
    style={StyleSheet.flatten([styles.chip, selected && styles.selected])}>
    <Text style={selected ? styles.selectedText : styles.chipText}>{label}</Text>
  </ScalePressable>;
}

function Suggestion({ item, index }: { item: RecommendationItem; index: number }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  return <FadeSlideIn delay={Math.min(index * 55, 280)} distance={14}>
    <Link href={{ pathname: '/places/[id]', params: { id: String(item.place_id) } }} asChild>
      <Pressable accessibilityRole="link" style={styles.card}>
        <View style={styles.cardTop}>
          <AnimatedBadge label={t('suggestionRank', item.rank)} tone="copper" />
          <Text style={styles.distance}>
            {item.distance_km.toLocaleString(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} {t('straight')}
          </Text>
        </View>
        <View style={styles.cardBody}>
          <View style={{ flex: 1, gap: 4 }}>
            <Text style={styles.title}>{item.name}</Text>
            <Text style={styles.line}>{[t(item.category), item.city].filter(Boolean).join(' · ')}</Text>
            {item.description_excerpt ? <Text style={styles.mutedLine} numberOfLines={2}>{item.description_excerpt}</Text> : null}
          </View>
          <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={18} color={colors.green} />
        </View>
        <Text style={styles.explanation}>{item.explanation}</Text>
      </Pressable>
    </Link>
  </FadeSlideIn>;
}

const useStyles = themed(colors => StyleSheet.create({
  label: { color: colors.ink, fontFamily: editorial, fontSize: 21 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { minHeight: 44, maxWidth: '100%', justifyContent: 'center', paddingHorizontal: 14, borderRadius: 20, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  selected: { backgroundColor: colors.green, borderColor: colors.green },
  chipText: { color: colors.green, fontWeight: '700', fontSize: 13 },
  selectedText: { color: colors.white, fontWeight: '700', fontSize: 13 },
  primary: { flexDirection: 'row', gap: 8, minHeight: 52, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.green, elevation: 4, shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 10, shadowOffset: { width: 0, height: 4 } },
  primaryText: { color: colors.white, fontWeight: '800', fontSize: 15 },
  secondary: { flexDirection: 'row', gap: 8, minHeight: 48, borderRadius: 16, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.pale, borderWidth: 1, borderColor: colors.line },
  secondaryText: { color: colors.green, fontWeight: '800' },
  disabled: { opacity: .45 },
  linkButton: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  link: { color: colors.green, fontWeight: '800' },
  note: { color: colors.muted, lineHeight: 21 },
  card: { padding: 16, gap: 8, borderRadius: 22, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, elevation: 3, shadowColor: '#000', shadowOpacity: 0.06, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  cardTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 },
  cardBody: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  title: { color: colors.ink, fontFamily: editorial, fontSize: 22 },
  line: { color: colors.ink, lineHeight: 21, fontWeight: '600' },
  mutedLine: { color: colors.muted, lineHeight: 20, fontSize: 13 },
  distance: { color: colors.green, fontWeight: '800', fontSize: 12 },
  explanation: { color: colors.muted, fontSize: 13, lineHeight: 19, paddingTop: 4, borderTopWidth: StyleSheet.hairlineWidth, borderColor: colors.line },
}));
