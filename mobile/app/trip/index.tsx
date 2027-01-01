import { useLocale } from '../../src/ui/Locale';
import { Picker } from "../../src/ui/Picker";
import { Link } from 'expo-router';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import MapView, { Marker, Polyline } from 'react-native-maps';
import { api } from '../../src/services/api';
import { ApiError } from '../../src/services/http';
import type { TripInput, TripPlan } from '../../src/types/api';
import { FadeSlideIn, PulseDot, ScalePressable } from '../../src/ui/Motion';
import { Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';
import { activeTrip, setActiveTrip } from '../../src/services/tripSession';
import { useSession } from '../../src/services/SessionProvider';
import { useRequest } from '../../src/services/useRequest';

const cities = ['Marrakech', 'Rabat', 'Casablanca', 'Fès', 'Tanger', 'Agadir', 'Meknès', 'Chefchaouen', 'Essaouira', 'Ouarzazate'];
const categories = ['Monument historique', 'Musée', 'Jardin', 'Montagne', 'Plage'];

function computeRegion(visits: { latitude: number; longitude: number }[]) {
  if (!visits.length) return null;
  let minLat = visits[0]!.latitude, maxLat = visits[0]!.latitude;
  let minLon = visits[0]!.longitude, maxLon = visits[0]!.longitude;
  for (const v of visits) {
    if (v.latitude < minLat) minLat = v.latitude;
    if (v.latitude > maxLat) maxLat = v.latitude;
    if (v.longitude < minLon) minLon = v.longitude;
    if (v.longitude > maxLon) maxLon = v.longitude;
  }
  return {
    latitude: (minLat + maxLat) / 2,
    longitude: (minLon + maxLon) / 2,
    latitudeDelta: Math.max(0.08, (maxLat - minLat) * 1.4),
    longitudeDelta: Math.max(0.08, (maxLon - minLon) * 1.4),
  };
}

export default function TripScreen() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const session = useSession();
  const [origin, setOrigin] = useState<string>('');
  const [destination, setDestination] = useState('Marrakech');
  const filters = useRequest(api.catalogueFilters);
  const [days, setDays] = useState('2');
  const [travelers, setTravelers] = useState('1');
  const [budget, setBudget] = useState('2000');
  const [interest, setInterest] = useState<string[]>([]);
  const [pace, setPace] = useState<'slow' | 'balanced' | 'active'>('balanced');
  const [reducedMobility, setReducedMobility] = useState(false);
  const [preferFree, setPreferFree] = useState(false);
  const [plan, updatePlan] = useState<TripPlan | null>(() => activeTrip());
  const setPlan = (value: TripPlan | null) => { setActiveTrip(value); updatePlan(value); };
  const [mode, setMode] = useState<'guided' | 'conversation'>('guided');
  const [message, setMessage] = useState(() => t('draftPrompt'));
  const userEditedMessage = useRef(false);
  useEffect(() => {
    if (!userEditedMessage.current) setMessage(t('draftPrompt'));
  }, [lang]);
  const [assistantAnswer, setAssistantAnswer] = useState('');
  const [pendingConfirmation, setPendingConfirmation] = useState<{ message: string; draft: TripInput } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState<TripPlan[]>([]);
  const [tripFeedback, setTripFeedback] = useState<string>('');
  const requestRef = useRef<AbortController | null>(null);
  useEffect(() => () => requestRef.current?.abort(), []);

  const cityOptions = filters.state.status === 'loaded' ? filters.state.data.cities : cities;
  const cityAliases = filters.state.status === 'loaded' ? filters.state.data.city_aliases : undefined;

  async function submit() {
    const duration = Number(days), count = Number(travelers), amount = Number(budget);
    if (!Number.isInteger(duration) || duration < 1 || duration > 10 || !Number.isInteger(count) || count < 1 ||
        !Number.isFinite(amount) || amount <= 0) { setError('badBudget'); return; }
    const payload: TripInput = {
      destination,
      ...(origin && origin !== destination ? { origin } : {}),
      days: duration,
      travelers: count,
      interests: interest,
      pace,
      mobility: reducedMobility ? 'reduced_mobility' : 'standard',
      transport: 'unknown',
      available_hours_per_day: 8,
      include_place_ids: [],
      avoid_place_ids: [],
      budget: {
        budget: amount, scope: 'total', currency: 'MAD', travelers: count, days: duration,
        comfort: 'standard', prefer_free: preferFree,
        costs: [
          { category: 'accommodation', pricing: 'unknown' },
          { category: 'intercity_transport', pricing: 'unknown' },
          { category: 'local_transport', pricing: 'unknown' },
          { category: 'food', pricing: 'unknown' },
          { category: 'activities', pricing: 'unknown' },
        ],
      },
    };
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setLoading(true); setError(''); setTripFeedback('');
    try {
      if (mode === 'conversation') {
        const answer = await api.plannerConversation(message, payload, false, controller.signal, lang);
        if (!controller.signal.aborted) {
          setAssistantAnswer(answer.answer);
          setPendingConfirmation(answer.requires_confirmation ? { message, draft: payload } : null);
          if (answer.plan) setPlan(answer.plan);
        }
      } else {
        const generated = await api.generateTrip(payload, controller.signal);
        if (!controller.signal.aborted) { setPlan(generated); setAssistantAnswer(''); }
      }
    } catch { if (!controller.signal.aborted) setError('plannerError'); }
    finally { if (requestRef.current === controller) { requestRef.current = null; setLoading(false); } }
  }

  async function confirmModification() {
    if (!pendingConfirmation || loading) return;
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setLoading(true); setError('');
    try {
      const answer = await api.plannerConversation(pendingConfirmation.message, pendingConfirmation.draft, true, controller.signal, lang);
      if (!controller.signal.aborted) {
        setAssistantAnswer(answer.answer);
        if (answer.plan) setPlan(answer.plan);
        setPendingConfirmation(null);
      }
    } catch { if (!controller.signal.aborted) setError('planConfirmError'); }
    finally { if (requestRef.current === controller) { requestRef.current = null; setLoading(false); } }
  }

  async function save() {
    if (!plan || session.state.status !== 'authenticated') return;
    setLoading(true); setError('');
    try { const stored = await api.saveTrip(plan, session.authorized); setPlan(stored); setSaved(await api.savedTrips(session.authorized)); }
    catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) { setSaved([]); setError('sessionExpired'); }
      else { setError('saveFail'); }
    } finally { setLoading(false); }
  }

  async function loadSaved() {
    setLoading(true); setError('');
    try { setSaved(await api.savedTrips(session.authorized)); }
    catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) { setSaved([]); setError('sessionExpired'); }
      else { setError('savedFail'); }
    } finally { setLoading(false); }
  }

  async function removeSaved(id: string) {
    setLoading(true); setError('');
    try { await api.deleteTrip(id, session.authorized); setSaved(current => current.filter(item => item.plan_id !== id)); }
    catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) { setSaved([]); setError('sessionExpired'); }
      else { setError('deleteFail'); }
    } finally { setLoading(false); }
  }

  function confirmRemoveSaved(id: string) {
    Alert.alert(t('deleteTripTitle'), t('deleteTripMessage'), [
      { text: t('cancel'), style: 'cancel' },
      { text: t('deletePlan'), style: 'destructive', onPress: () => void removeSaved(id) },
    ]);
  }

  function swapCities() {
    if (!origin) return;
    const prevOrigin = origin;
    setOrigin(destination);
    setDestination(prevOrigin);
  }

  const visits = useMemo(() => plan?.days.flatMap(day => day.visits) ?? [], [plan]);
  const mapRegion = useMemo(() => computeRegion(visits), [visits]);
  const slotLabel = (slot?: 'morning' | 'midday' | 'afternoon' | null) => {
    if (slot === 'morning') return t('morningSlot');
    if (slot === 'midday') return t('middaySlot');
    if (slot === 'afternoon') return t('afternoonSlot');
    return null;
  };
  const highlightLabel = (code: string) => {
    if (code === 'wheelchair_accessible') return t('accessibleTag');
    if (code === 'free_entry') return t('freeTag');
    if (code === 'trusted_source') return t('trustedTag');
    return code;
  };

  return <Screen top={false}>
    <FadeSlideIn delay={0} distance={10}>
      <Text style={styles.eyebrow}>{t('planner')}</Text>
      <Text accessibilityRole="header" style={styles.title}>{t('planTitle')}</Text>
      <Text style={styles.copy}>{t('missingPrices')}</Text>
    </FadeSlideIn>

    <View style={styles.chips}>
      <Chip label={t('guided')} active={mode === 'guided'} onPress={() => setMode('guided')} />
      <Chip label={t('conversation')} active={mode === 'conversation'} onPress={() => setMode('conversation')} />
    </View>

    {mode === 'conversation' ? <TextInput accessibilityLabel={t('tripPrompt')} placeholder={t('draftPrompt')} placeholderTextColor={colors.muted}
      value={message} onChangeText={value => { userEditedMessage.current = true; setMessage(value); }} multiline maxLength={1200}
      style={[styles.conversation, { textAlign: isRtl ? 'right' : 'left' }]} /> : null}

    <View style={styles.routeFormCard}>
      <Text style={styles.label}>{t('originCity')}</Text>
      <Picker aliases={cityAliases} options={['', ...cityOptions]} value={origin} select={setOrigin} />
      {origin ? <Pressable accessibilityRole="button" accessibilityLabel={t('swapCities')} onPress={swapCities} style={styles.swapBtn}>
        <Ionicons name="swap-vertical-outline" size={18} color={colors.green} />
        <Text style={styles.chipText}>{origin} ⇄ {destination}</Text>
      </Pressable> : null}
      <Text style={styles.label}>{t('destinationCity')}</Text>
      <Picker aliases={cityAliases} options={cityOptions} value={destination} select={setDestination} />
    </View>

    <View style={styles.row}>
      <Field label={t('days')} value={days} setValue={setDays} />
      <Field label={t('people')} value={travelers} setValue={setTravelers} />
      <Field label={t('budget')} value={budget} setValue={setBudget} />
    </View>

    <Text style={styles.label}>{t('pace')}</Text>
    <View style={styles.chips}>
      {(['slow', 'balanced', 'active'] as const).map(value =>
        <Chip key={value} label={{ slow: t('slow'), balanced: t('balanced'), active: t('active') }[value]} active={pace === value} onPress={() => setPace(value)} />
      )}
    </View>

    <Text style={styles.label}>{t('interests')}</Text>
    <View style={styles.chips}>
      {categories.map(value =>
        <Chip key={value} label={t(value)} active={interest.includes(value)} onPress={() => setInterest(current => current.includes(value) ? current.filter(x => x !== value) : [...current, value])} />
      )}
    </View>

    <View style={styles.chips}>
      <Chip label={t('reducedMobility')} active={reducedMobility} onPress={() => setReducedMobility(v => !v)} />
      <Chip label={t('preferFreeLabel')} active={preferFree} onPress={() => setPreferFree(v => !v)} />
    </View>

    <ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={submit} disabled={loading} style={[styles.button, loading && styles.disabled]}>
      {loading ? <ActivityIndicator color={colors.white} /> : <><Ionicons name="sparkles-outline" size={18} color={colors.white}/><Text style={styles.buttonText}>{t('generate')}</Text></>}
    </ScalePressable>

    {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
    {assistantAnswer ? <FadeSlideIn distance={10}><Text accessibilityLiveRegion="polite" style={[styles.copy, /[\u0600-\u06ff]/.test(assistantAnswer) && styles.rtl]}>{assistantAnswer}</Text></FadeSlideIn> : null}
    {pendingConfirmation ? <ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={confirmModification} disabled={loading} style={[styles.button, loading && styles.disabled]}>
      <Text style={styles.buttonText}>{t('confirm')}</Text>
    </ScalePressable> : null}

    {plan ? <>
      {plan.route_summary ? <FadeSlideIn delay={40} distance={14} style={styles.routeBanner}>
        <PulseDot color={colors.gold} size={10} />
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={styles.routeBannerTitle}>{plan.route_summary.origin} → {plan.route_summary.destination}</Text>
          <Text style={styles.routeBannerMeta}>
            {plan.route_summary.corridor_distance_km.toLocaleString(lang)} {t('kmUnit')} · {plan.route_summary.en_route_stops.toLocaleString(lang)} {t('routeStopsLabel')}
          </Text>
        </View>
      </FadeSlideIn> : null}

      <FadeSlideIn delay={90} distance={14} style={styles.budget}>
        <Text style={styles.cardTitle}>{t('costs')}</Text>
        <Text style={styles.copy}>{t('available')} · {Number(plan.budget.available_total).toLocaleString(lang)} {t('madUnit')} · {t('known')} · {Number(plan.budget.payable_total).toLocaleString(lang)} {t('madUnit')}</Text>
        <Text style={styles.warning}>{t('provisional')} · {Number(plan.budget.remaining_known).toLocaleString(lang)} {t('madUnit')} · {plan.budget.unknown_categories.length.toLocaleString(lang)} {t('unknownCosts')}</Text>
      </FadeSlideIn>

      {mapRegion ? <FadeSlideIn delay={140} distance={14}>
        <MapView key={`${plan.route_summary?.origin ?? ''}-${plan.request.destination}-${visits.length}`} userInterfaceStyle={colors.isDark ? 'dark' : 'light'} style={styles.map} initialRegion={mapRegion}>
          {visits.length >= 2 ? <Polyline coordinates={visits} strokeColor={colors.copper} strokeWidth={3} lineDashPattern={[6, 4]} /> : null}
          {visits.map((visit, index) => (
            <Marker
              key={`${visit.place_id}-${index}`}
              coordinate={visit}
              pinColor={visit.segment === 'en_route' ? colors.copper : colors.green}
              title={`${index + 1}. ${visit.name}`}
              description={visit.segment === 'en_route' ? t('enRouteBadge') : t(visit.category)}
            />
          ))}
        </MapView>
      </FadeSlideIn> : null}

      {plan.days.map((day, dayIdx) => <FadeSlideIn key={day.day} delay={Math.min(180 + dayIdx * 70, 400)} distance={16} style={styles.card}>
        <View style={{ gap: 2 }}>
          <Text style={styles.cardTitle}>{t('dayLabel')} {day.day.toLocaleString(lang)}</Text>
          {day.theme ? <Text style={styles.themeText}>{day.theme}</Text> : null}
          <Text style={styles.meta}>{day.straight_line_distance_km.toLocaleString(lang)} {t('straight')} · {day.visit_minutes.toLocaleString(lang)} {t('minutes')}</Text>
        </View>
        {day.visits.map((visit, i) => <Link key={visit.place_id} href={{ pathname: '/places/[id]', params: { id: String(visit.place_id) } }} asChild>
          <Pressable accessibilityRole="link" style={styles.visit}>
            <View style={StyleSheet.flatten([styles.numberBadge, visit.segment === 'en_route' && styles.enRouteBadgeCircle])}>
              <Text style={styles.numberText}>{i + 1}</Text>
            </View>
            <View style={{ flex: 1, gap: 4 }}>
              <View style={styles.badgeRow}>
                {visit.segment === 'en_route' ? <Text style={styles.enRoutePill}>{t('enRouteBadge')}</Text> : null}
                {slotLabel(visit.time_slot) ? <Text style={styles.slotPill}>{slotLabel(visit.time_slot)}</Text> : null}
                {visit.detour_km !== null && visit.detour_km !== undefined ? <Text style={styles.meta}>+{visit.detour_km.toLocaleString(lang)} {t('kmUnit')} {t('detourLabel')}</Text> : null}
              </View>
              <Text style={styles.visitName}>{visit.name}</Text>
              <Text style={styles.meta}>{[t(visit.category), visit.city].filter(Boolean).join(' · ')} · {t('duration')} {visit.visit_minutes.toLocaleString(lang)} {t('minuteUnit')}</Text>
              {visit.highlights && visit.highlights.length ? <View style={styles.badgeRow}>
                {visit.highlights.map(code => <Text key={code} style={styles.highlightPill}>{highlightLabel(code)}</Text>)}
              </View> : null}
              {visit.from_previous ? <Text style={styles.meta}>{t('previousStop')} · {visit.from_previous.distance_km.toLocaleString(lang)} {t('straight')} · {t('unknownTime')}</Text> : null}
            </View>
          </Pressable>
        </Link>)}
        {day.notes.map(note => <Text key={note} style={styles.meta}>• {note}</Text>)}
      </FadeSlideIn>)}

      {plan.en_route_alternatives && plan.en_route_alternatives.length ? <FadeSlideIn delay={220} distance={12} style={styles.card}>
        <Text style={styles.label}>{t('enRouteAlternatives')}</Text>
        {plan.en_route_alternatives.map(alt => (
          <Text key={alt.place_id} style={styles.meta}>
            • {alt.name} ({[t(alt.category), alt.city].filter(Boolean).join(' · ')}{alt.detour_km !== undefined && alt.detour_km !== null ? `, +${alt.detour_km.toLocaleString(lang)} ${t('kmUnit')}` : ''})
          </Text>
        ))}
      </FadeSlideIn> : null}

      {plan.warnings.map(text => <Text key={text} style={styles.warning}>• {text}</Text>)}
      {session.state.status === 'authenticated' ? <ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={save} disabled={loading} style={[styles.button, loading && styles.disabled]}>
        <Text style={styles.buttonText}>{plan.plan_id ? t('copyPlan') : t('keepPlan')}</Text>
      </ScalePressable> : <Text style={styles.copy}>{t('signInPlan')}</Text>}
      {session.state.status === 'authenticated' ? <View style={styles.chips}>
        {tripFeedback ? <Text style={styles.meta}>{t('feedbackSent')}</Text> : <>
          <Chip label={`👍 ${t('feedbackHelpful')}`} active={false} onPress={() => void api.submitFeedback(
            { target_type: 'planner', target_ref: plan.plan_id ?? `${plan.request.destination}-${plan.request.days}d`, verdict: 'helpful' },
            session.authorized,
          ).then(() => setTripFeedback('helpful')).catch(() => setError('feedbackError'))} />
          <Chip label={`👎 ${t('feedbackInaccurate')}`} active={false} onPress={() => void api.submitFeedback(
            { target_type: 'planner', target_ref: plan.plan_id ?? `${plan.request.destination}-${plan.request.days}d`, verdict: 'inaccurate' },
            session.authorized,
          ).then(() => setTripFeedback('inaccurate')).catch(() => setError('feedbackError'))} />
        </>}
      </View> : null}
    </> : null}

    {session.state.status === 'authenticated' ? <><Pressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={loadSaved} disabled={loading} style={[styles.chip, loading && styles.disabled]}>
      <Text style={styles.chipText}>{t('myPlans')}</Text></Pressable>
      {saved.map((item, index) => <View key={item.plan_id ?? String(index)} style={styles.card}><Pressable accessibilityRole="button" style={styles.savedItem} onPress={() => setPlan(item)}>
        <Text style={styles.visitName}>{item.request.origin ? `${item.request.origin} → ` : ''}{item.request.destination} · {item.request.days.toLocaleString(lang)} {t('days')}</Text>
        <Text style={styles.meta}>{item.request.travelers.toLocaleString(lang)} {t('people')} · {Number(item.budget.available_total).toLocaleString(lang)} {t('madUnit')}</Text>
      </Pressable>{item.plan_id ? <Pressable accessibilityRole="button" style={styles.deleteButton} onPress={() => confirmRemoveSaved(item.plan_id!)}><Text style={styles.error}>{t('deletePlan')}</Text></Pressable> : null}</View>)}</> : null}
  </Screen>;
}

function Chip({ label, active, onPress }: { label: string; active: boolean; onPress(): void }) {
  const styles = useStyles();
  return <ScalePressable onPress={onPress} activeScale={0.95} accessibilityRole="button" accessibilityState={{ selected: active }} style={[styles.chip, active && styles.chipActive]}><Text style={[styles.chipText, active && styles.chipTextActive]}>{label}</Text></ScalePressable>;
}
function Field({ label, value, setValue }: { label: string; value: string; setValue(v: string): void }) {
  const colors = useColors(); const styles = useStyles(); const { isRtl } = useLocale();
  return <View style={styles.field}><Text style={styles.label}>{label}</Text><TextInput accessibilityLabel={label} placeholder={label} placeholderTextColor={colors.muted} keyboardType="number-pad" value={value} onChangeText={setValue} style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]} /></View>;
}

const useStyles = themed(colors => StyleSheet.create({
  eyebrow: { color: colors.copper, fontWeight: '800', fontSize: 11, letterSpacing: 1 },
  title: { fontFamily: editorial, fontSize: 34, color: colors.ink },
  copy: { color: colors.muted, lineHeight: 21 },
  rtl: { textAlign: 'right', writingDirection: 'rtl' },
  label: { color: colors.ink, fontWeight: '700', marginTop: 4 },
  routeFormCard: { padding: 14, borderRadius: 18, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, gap: 8, elevation: 1, shadowColor: '#000', shadowOpacity: 0.04, shadowRadius: 6, shadowOffset: { width: 0, height: 2 } },
  swapBtn: { flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: 6, minHeight: 40, paddingHorizontal: 12, borderRadius: 14, backgroundColor: colors.pale },
  routeBanner: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 16, borderRadius: 18, backgroundColor: colors.green, elevation: 3, shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 10, shadowOffset: { width: 0, height: 4 } },
  routeBannerTitle: { color: colors.white, fontFamily: editorial, fontSize: 22 },
  routeBannerMeta: { color: colors.gold, fontSize: 13, fontWeight: '700' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, paddingVertical: 9, borderRadius: 18, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  chipActive: { backgroundColor: colors.green, borderColor: colors.green },
  chipText: { color: colors.green, fontWeight: '600' },
  chipTextActive: { color: colors.white, fontWeight: '700' },
  row: { flexDirection: 'row', gap: 8 },
  field: { flex: 1, gap: 5 },
  input: { minHeight: 44, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, borderRadius: 12, padding: 10, color: colors.ink },
  conversation: { minHeight: 80, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, borderRadius: 14, padding: 12, color: colors.ink, textAlignVertical: 'top' },
  button: { minHeight: 52, borderRadius: 16, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8, elevation: 3, shadowColor: '#000', shadowOpacity: 0.12, shadowRadius: 8, shadowOffset: { width: 0, height: 3 } },
  buttonText: { color: colors.white, fontWeight: '800' },
  disabled: { opacity: .5 },
  error: { color: colors.danger },
  savedItem: { minHeight: 44, justifyContent: 'center', gap: 4 },
  deleteButton: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  budget: { padding: 16, borderRadius: 18, backgroundColor: colors.pale, gap: 6 },
  map: { height: 270, borderRadius: 20, overflow: 'hidden' },
  card: { padding: 16, borderRadius: 20, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, gap: 10, elevation: 2, shadowColor: '#000', shadowOpacity: 0.05, shadowRadius: 8, shadowOffset: { width: 0, height: 3 } },
  cardTitle: { fontFamily: editorial, fontSize: 23, color: colors.ink },
  themeText: { color: colors.copper, fontWeight: '700', fontSize: 13 },
  meta: { color: colors.muted, fontSize: 12, lineHeight: 18 },
  visit: { minHeight: 44, flexDirection: 'row', gap: 10, paddingTop: 10, borderTopWidth: 1, borderColor: colors.line },
  numberBadge: { backgroundColor: colors.green, width: 26, height: 26, borderRadius: 13, alignItems: 'center', justifyContent: 'center' },
  enRouteBadgeCircle: { backgroundColor: colors.copper },
  numberText: { color: colors.white, fontSize: 12, fontWeight: '800' },
  badgeRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 6 },
  enRoutePill: { fontSize: 10, fontWeight: '800', color: colors.white, backgroundColor: colors.copper, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 8, overflow: 'hidden' },
  slotPill: { fontSize: 10, fontWeight: '700', color: colors.green, backgroundColor: colors.pale, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 8, overflow: 'hidden' },
  highlightPill: { fontSize: 10, fontWeight: '700', color: colors.copper, backgroundColor: colors.warningBg, paddingHorizontal: 7, paddingVertical: 2, borderRadius: 7, overflow: 'hidden' },
  visitName: { color: colors.ink, fontWeight: '700', fontSize: 15 },
  warning: { color: colors.copper, lineHeight: 20 },
}));
