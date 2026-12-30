import { useLocale } from '../../src/ui/Locale';
import { Picker } from "../../src/ui/Picker";
import { useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Linking, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { api } from '../../src/services/api';
import { isTravelKind, mergeGovernmentPage, type TravelKind } from '../../src/services/travel';
import type { GovernmentRecord, TravelFilters } from '../../src/types/api';
import { Feedback } from '../../src/ui/Feedback';
import { Heading, Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';

const config = {
  hotels: { title: 'hotels', eyebrow: 'ANNUAIRE 2010', filter: 'province', filterKey: 'hotel_provinces' },
  agencies: { title: 'agencies', eyebrow: 'ANNUAIRE HISTORIQUE', filter: 'city', filterKey: 'agency_cities' },
  guides: { title: 'guides', eyebrow: 'ANNUAIRE HISTORIQUE', filter: 'city', filterKey: 'guide_cities' },
  statistics: { title: 'statistics', eyebrow: 'STATISTIQUES OFFICIELLES', filter: 'indicator', filterKey: 'statistic_indicators' },
} as const;

export default function TravelList() {
  const { t } = useLocale();
  const { kind } = useLocalSearchParams<{ kind: string }>();
  if (!isTravelKind(kind)) return <Screen top={false}><Feedback message={t('unknownSection')} /></Screen>;
  return <Directory key={kind} kind={kind} />;
}

function Directory({ kind }: { kind: TravelKind }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const details = config[kind];
  const [query, setQuery] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [filter, setFilter] = useState('');
  const [filters, setFilters] = useState<TravelFilters | null>(null);
  const [page, setPage] = useState({ items: [] as GovernmentRecord[], total: 0, next: 0, hasMore: false });
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState(false);
  const active = useRef<AbortController | null>(null);
  const load = useCallback(async (offset = 0) => {
    active.current?.abort();
    const request = new AbortController(); active.current = request; setBusy(true); setError(false);
    try {
      const params: Record<string, string | number> = { limit: 20, offset };
      if (submitted && kind !== 'guides') params[kind === 'statistics' ? 'dimension' : 'q'] = submitted;
      if (filter) params[details.filter] = filter;
      const data = await api.travel(kind, request.signal, params);
      if (!request.signal.aborted) setPage(previous => mergeGovernmentPage(previous.items, data, offset === 0));
    } catch { if (!request.signal.aborted) setError(true); }
    finally { if (active.current === request) { active.current = null; setBusy(false); } }
  }, [details.filter, filter, kind, submitted]);
  useEffect(() => { void load(); return () => active.current?.abort(); }, [load]);
  useEffect(() => { const timer = setTimeout(() => setSubmitted(query.trim()), 350); return () => clearTimeout(timer); }, [query]);
  useEffect(() => { const controller = new AbortController(); api.travelFilters(controller.signal)
    .then(setFilters).catch(() => undefined); return () => controller.abort(); }, []);
  const options = filters?.[details.filterKey] ?? [];
  return <Screen top={false} refresh={{ active: busy && page.items.length > 0, run: () => void load() }}>
    <Heading eyebrow={t(details.eyebrow)} title={t(kind)}
      subtitle={t('historical')} />
    {kind !== 'guides' ? <View style={styles.search}>
      <TextInput accessibilityLabel={t('lookup')} value={query} onChangeText={setQuery} maxLength={100}
        placeholder={t(kind === 'statistics' ? 'directoryQuery' : 'addressField')}
        placeholderTextColor={colors.muted} returnKeyType="search" onSubmitEditing={() => setSubmitted(query.trim())}
        style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]} />
      <Pressable accessibilityRole="button" onPress={() => setSubmitted(query.trim())} style={styles.searchButton}>
        <Text style={styles.searchLabel}>{t('lookup')}</Text>
      </Pressable>
    </View> : <Text style={styles.count}>{t("guidePrivacy")}</Text>}
    {options.length ? <Picker options={options} value={filter} select={setFilter} clearable /> : null}
    {!busy && !error ? <Text accessibilityLiveRegion="polite" style={styles.count}>{page.total.toLocaleString(lang)} {t('units')}</Text> : null}
    {error ? <Feedback message={t('noRecords')} retry={() => void load()} /> : null}
    {busy && !page.items.length ? <Feedback /> : null}
    {!busy && !error && !page.items.length ? <Feedback message={t('noMatches')} /> : null}
    {page.items.map(item => <RecordCard key={item.id} kind={kind} item={item} />)}
    {page.hasMore && !busy ? <Pressable accessibilityRole="button" style={styles.more} onPress={() => void load(page.next)}>
      <Text style={styles.searchLabel}>{t('next')}</Text>
    </Pressable> : null}
    {busy && page.items.length ? <Feedback /> : null}
  </Screen>;
}

function Chip({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  const styles = useStyles();
  return <Pressable accessibilityRole="button" accessibilityState={{ selected }} onPress={onPress}
    style={StyleSheet.flatten([styles.chip, selected && styles.chipActive])}>
    <Text numberOfLines={1} style={selected ? styles.chipLabelActive : styles.chipLabel}>{label}</Text>
  </Pressable>;
}

function RecordCard({ kind, item }: { kind: TravelKind; item: GovernmentRecord }) {
  const styles = useStyles();
  const { t, lang } = useLocale();
  const hotel = kind === 'hotels' ? item as Extract<GovernmentRecord, { reference_year: number }> : null;
  const agency = kind === 'agencies' ? item as Extract<GovernmentRecord, { approval: string | null }> : null;
  const guide = kind === 'guides' ? item as Extract<GovernmentRecord, { last_name: string }> : null;
  const stat = kind === 'statistics' ? item as Extract<GovernmentRecord, { indicator: string }> : null;
  const title = hotel?.name ?? agency?.name ?? (guide ? guide.last_name === 'Guide' && !guide.first_name ? t('anonymous') : [guide.first_name, guide.last_name].filter(Boolean).join(' ') : null)
    ?? stat?.dimension_value ?? stat?.indicator ?? '';
  const lines = hotel ? [hotel.province, hotel.classification, hotel.address, `${t('referenceYear')} ${hotel.reference_year}`] :
    agency ? [agency.city, agency.address, agency.approval && `${t('publishedApproval')} ${agency.approval}`,
      agency.recorded_year && `${t('recordedYear')} ${agency.recorded_year}`, agency.contact_details] :
    guide ? [guide.city, guide.category, guide.working_language && `${t('publishedLanguages')} ${guide.working_language}`] :
    stat ? [stat.indicator, stat.year ? `${t('yearLabel')} ${stat.year}` : stat.period && `${t('periodLabel')} ${stat.period}`,
      `${t('publishedValue')} ${stat.value.toLocaleString(lang)} ${stat.unit ?? ''}`, stat.is_aggregate && t('aggregatedValue')] : [];
  const email = hotel?.email ?? agency?.contact_details?.match(/[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}/)?.[0] ?? null;
  const rawPhone = hotel?.phone ?? agency?.contact_details?.match(/(?:^|[\s;,])(?:tél(?:éphone)?\.?|tel|phone)\s*:?\s*([+\d][\d .()-]{7,})/i)?.[1] ?? '';
  const phone = /^\+?\d{9,15}$/.test(rawPhone.replace(/[ .()-]/g, '')) ? rawPhone : null;
  const open = async (url: string) => { try { await Linking.openURL(url); }
    catch { Alert.alert(t('coordinateDown'), t('openContact')); } };
  return <View style={styles.card}>
    <Text accessibilityRole="header" style={styles.cardTitle}>{title}</Text>
    {lines.filter(Boolean).map((line, index) => <Text key={`${line}-${index}`} style={styles.line}>{line}</Text>)}
    {email ? <Pressable accessibilityRole="link" style={styles.contact} onPress={() => void open(`mailto:${email}`)}>
      <Text style={styles.contactLabel}>{email}</Text></Pressable> : null}
    {phone ? <Pressable accessibilityRole="link" style={styles.contact}
      onPress={() => void open(`tel:${phone.replace(/[^+\d]/g, '')}`)}><Text style={styles.contactLabel}>{phone}</Text></Pressable> : null}
    <View style={styles.notice}><Text style={styles.noticeText}>{item.freshness_note}</Text></View>
    <Text style={styles.source}>{t('officialSource')} {item.source_file}</Text>
  </View>;
}

const useStyles = themed(colors => StyleSheet.create({
  search: { gap: 9 }, input: { minHeight: 50, borderWidth: 1, borderColor: colors.line, borderRadius: 15,
    paddingHorizontal: 14, backgroundColor: colors.white, color: colors.ink, fontSize: 16 },
  searchButton: { minHeight: 45, borderRadius: 13, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center' },
  searchLabel: { color: colors.white, fontWeight: '800' }, filters: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { maxWidth: '100%', minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, borderRadius: 20,
    borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white }, chipActive: { backgroundColor: colors.green },
  chipLabel: { color: colors.green, fontWeight: '700' }, chipLabelActive: { color: colors.white, fontWeight: '700' },
  count: { color: colors.muted, fontWeight: '700' }, card: { padding: 17, gap: 7, borderRadius: 20,
    borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  cardTitle: { color: colors.ink, fontFamily: editorial, fontSize: 22 }, line: { color: colors.ink, lineHeight: 21 },
  contact: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 11, borderRadius: 11, backgroundColor: colors.pale },
  contactLabel: { color: colors.green, fontWeight: '800' }, notice: { padding: 10, borderRadius: 11, backgroundColor: colors.warningBg },
  noticeText: { color: colors.copper, lineHeight: 19, fontSize: 13, fontWeight: '600' },
  source: { color: colors.muted, fontSize: 12 }, more: { minHeight: 48, borderRadius: 15, alignItems: 'center',
    justifyContent: 'center', backgroundColor: colors.green },
}));
