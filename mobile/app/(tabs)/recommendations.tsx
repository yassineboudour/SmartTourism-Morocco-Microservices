import { useLocale } from '../../src/ui/Locale';
import { Picker } from "../../src/ui/Picker";
import * as Location from 'expo-location';
import { Link } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '../../src/services/api';
import { useRequest } from '../../src/services/useRequest';
import type { CatalogueFilters, RecommendationItem } from '../../src/types/api';
import { Feedback } from '../../src/ui/Feedback';
import { Heading, Screen } from '../../src/ui/Screen';
import { editorial, themed } from '../../src/ui/theme';

const emptyFilters: CatalogueFilters = { categories: [], cities: [] };

export default function RecommendationsScreen() {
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
    try { const data = await api.recommendations({ categories, radius_km: radius, limit: 8, diversity: true,
        ...(position ?? { city }) }, request.signal);
      if (!request.signal.aborted) { setItems(data.items); setLimitations(data.limitations);
        setReference(data.reference === 'user_coordinates' ? 'currentGps' : 'cityCentre'); setStatus('idle'); }
    } catch { if (!request.signal.aborted) setStatus('error'); }
  };
  const toggle = (value: string) => setCategories(current => {
    if (current.includes(value)) return current.filter(item => item !== value);
    if (current.length >= 6) { setMessage('maxInterests'); return current; }
    return [...current, value];
  });
  return <Screen refresh={{ active: status === 'loading', run: () => void recommend() }}>
    <Heading eyebrow={t('hybrid')} title={t('personal')}
      subtitle={t('preference')} />
    {filtersRequest.state.status === 'error' ? <Feedback message={t('filtersUnavailable')} retry={filtersRequest.retry} /> : null}
    <Text style={styles.label}>{t('interests')}</Text><View style={styles.wrap}>{filters.categories.map(value =>
      <Chip key={value} label={t(value)} selected={categories.includes(value)} press={() => toggle(value)} />)}</View>
    {!position ? <Picker aliases={filters.city_aliases} options={filters.cities} value={city} select={setCity} /> : null}
    <Text style={styles.label}>{t('radius')}</Text><View style={styles.wrap}>{[20, 50, 100].map(value =>
      <Chip key={value} label={`${value} ${t('kmUnit')}`} selected={radius === value} press={() => setRadius(value)} />)}</View>
    <Pressable accessibilityRole="button" disabled={locating} accessibilityState={{ disabled: locating, busy: locating }}
      style={StyleSheet.flatten([styles.secondary, locating && styles.disabled])} onPress={() => void locate()}><Text style={styles.secondaryText}>
      {locating ? t('locating') : position ? t('locationRefresh') : t('useMyLocation')}</Text></Pressable>
    {position ? <Pressable accessibilityRole="button" style={styles.linkButton} onPress={() => { setPosition(null); setMessage(''); }}>
      <Text style={styles.link}>{t('stopGPS')}</Text></Pressable> : null}
    {message ? <Text accessibilityLiveRegion="polite" style={styles.note}>{t(message)}</Text> : null}
    <Pressable accessibilityRole="button" disabled={!position && !city} accessibilityState={{ disabled: !position && !city }}
      style={StyleSheet.flatten([styles.primary, !position && !city && styles.disabled])} onPress={() => void recommend()}>
      <Text style={styles.primaryText}>{t('mySuggestions')}</Text></Pressable>
    {status === 'loading' ? <Feedback /> : null}{status === 'error' ? <Feedback message={t('recsDown')}
      retry={() => void recommend()} /> : null}
    {status === 'idle' && !items.length ? <Text style={styles.note}>{t('coldStartNote')}</Text> : null}
    {items.map(item => <Suggestion key={item.place_id} item={item} />)}
    {reference ? <Text style={styles.note}>{t('distanceReference')} {t(reference)}.</Text> : null}
    {limitations.map(value => <Text key={value} style={styles.note}>{t('limitationPrefix')} {value}</Text>)}
    {categories.length || position ? <Pressable accessibilityRole="button" style={styles.linkButton} onPress={() => { setCategories([]); setPosition(null); setItems([]); setLimitations([]); setReference(''); }}>
      <Text style={styles.link}>{t('resetPreferences')}</Text></Pressable> : null}
  </Screen>;
}
function Chip({ label, selected, press }: { label: string; selected: boolean; press: () => void }) {
  const styles = useStyles();
  return <Pressable accessibilityRole="button" accessibilityState={{ selected }} onPress={press}
    style={StyleSheet.flatten([styles.chip, selected && styles.selected])}><Text style={selected ? styles.selectedText : styles.chipText}>{label}</Text></Pressable>;
}
function Suggestion({ item }: { item: RecommendationItem }) {
  const styles = useStyles();
  const { t, lang } = useLocale();
  return <Link href={{ pathname: '/places/[id]', params: { id: String(item.place_id) } }} asChild><Pressable accessibilityRole="link" style={styles.card}>
    <Text style={styles.rank}>{t('suggestionRank', item.rank)}</Text><Text style={styles.title}>{item.name}</Text>
    <Text style={styles.line}>{[t(item.category), item.city].filter(Boolean).join(' · ')}</Text>
    {item.description_excerpt ? <Text style={styles.line}>{item.description_excerpt}</Text> : null}
    <Text style={styles.distance}>{item.distance_km.toLocaleString(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} {t('straight')}</Text><Text style={styles.explanation}>{item.explanation}</Text>
  </Pressable></Link>;
}
const useStyles = themed(colors => StyleSheet.create({ label: { color: colors.ink, fontFamily: editorial, fontSize: 21 }, wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { minHeight: 44, maxWidth: '100%', justifyContent: 'center', paddingHorizontal: 12, borderRadius: 22, backgroundColor: colors.white,
    borderWidth: 1, borderColor: colors.line }, selected: { backgroundColor: colors.green }, chipText: { color: colors.green, fontWeight: '700' },
  selectedText: { color: colors.white, fontWeight: '700' }, primary: { minHeight: 50, borderRadius: 15, alignItems: 'center', justifyContent: 'center',
    backgroundColor: colors.green }, primaryText: { color: colors.white, fontWeight: '800' }, secondary: { minHeight: 48, borderRadius: 15,
    alignItems: 'center', justifyContent: 'center', backgroundColor: colors.pale }, secondaryText: { color: colors.green, fontWeight: '800' },
  disabled: { opacity: .45 }, linkButton: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' }, link: { color: colors.green, fontWeight: '800' }, note: { color: colors.muted, lineHeight: 21 },
  card: { padding: 17, gap: 7, borderRadius: 20, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  rank: { color: colors.copper, fontWeight: '800', fontSize: 11, letterSpacing: 1.3 }, title: { color: colors.ink, fontFamily: editorial, fontSize: 23 },
  line: { color: colors.ink, lineHeight: 21 }, distance: { color: colors.green, fontWeight: '800' }, explanation: { color: colors.muted, fontSize: 13, lineHeight: 19 } }));
