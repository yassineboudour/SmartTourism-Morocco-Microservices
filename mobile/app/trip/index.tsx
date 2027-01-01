import { useLocale } from '../../src/ui/Locale';
import { Picker } from '../../src/ui/Picker';
import { Link } from 'expo-router';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useMemo, useRef, useState, type ComponentProps } from 'react';
import { ActivityIndicator, Alert, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import MapView, { Marker, Polyline } from 'react-native-maps';
import { api } from '../../src/services/api';
import {
  CURRENCIES,
  FALLBACK_RATES,
  formatMoney,
  getExchangeRates,
  type CurrencyCode,
  type ExchangeRates,
} from '../../src/services/currency';
import { ApiError } from '../../src/services/http';
import type { DayWeather, TripInput, TripPlan, WeatherCondition } from '../../src/types/api';
import { AnimatedBadge, FadeSlideIn, GlassCard, PulseDot, ScalePressable } from '../../src/ui/Motion';
import { Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';
import { activeTrip, clearActiveTrip, hydrateActiveTrip, setActiveTrip } from '../../src/services/tripSession';
import { useSession } from '../../src/services/SessionProvider';
import { useRequest } from '../../src/services/useRequest';

const cities = ['Marrakech', 'Rabat', 'Casablanca', 'Fès', 'Tanger', 'Agadir', 'Meknès', 'Chefchaouen', 'Essaouira', 'Ouarzazate'];
const categories = ['Monument historique', 'Musée', 'Jardin', 'Montagne', 'Plage'];

function weatherIcon(condition: WeatherCondition): ComponentProps<typeof Ionicons>['name'] {
  switch (condition) {
    case 'clear': return 'sunny-outline';
    case 'partly_cloudy': return 'partly-sunny-outline';
    case 'cloudy': return 'cloud-outline';
    case 'fog': return 'cloudy-outline';
    case 'rain': return 'rainy-outline';
    case 'storm': return 'thunderstorm-outline';
    case 'snow': return 'snow-outline';
    default: return 'partly-sunny-outline';
  }
}

function weatherLabelKey(condition: WeatherCondition): string {
  switch (condition) {
    case 'clear': return 'weatherClear';
    case 'partly_cloudy': return 'weatherPartlyCloudy';
    case 'cloudy': return 'weatherCloudy';
    case 'fog': return 'weatherFog';
    case 'rain': return 'weatherRain';
    case 'storm': return 'weatherStorm';
    case 'snow': return 'weatherSnow';
    default: return 'weatherPartlyCloudy';
  }
}

function computeRegion(points: { latitude: number; longitude: number }[]) {
  if (!points.length) return null;
  let minLat = points[0]!.latitude, maxLat = points[0]!.latitude;
  let minLon = points[0]!.longitude, maxLon = points[0]!.longitude;
  for (const v of points) {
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
  const [restoredOffline, setRestoredOffline] = useState(false);
  const setPlan = (value: TripPlan | null, fromCache = false) => {
    setActiveTrip(value);
    updatePlan(value);
    setRestoredOffline(fromCache);
  };
  const [currency, setCurrency] = useState<CurrencyCode>('MAD');
  const [fxRates, setFxRates] = useState<ExchangeRates>(FALLBACK_RATES);
  const [mode, setMode] = useState<'guided' | 'conversation'>('guided');
  const [message, setMessage] = useState(() => t('draftPrompt'));
  const userEditedMessage = useRef(false);
  useEffect(() => {
    if (!userEditedMessage.current) setMessage(t('draftPrompt'));
  }, [lang]);

  // Hydrate offline cached trip if memory is empty
  useEffect(() => {
    let mounted = true;
    if (!activeTrip()) {
      void hydrateActiveTrip().then(cached => {
        if (mounted && cached) {
          updatePlan(cached);
          setRestoredOffline(true);
        }
      });
    }
    return () => { mounted = false; };
  }, []);

  // Load daily indicative FX rates from Frankfurter (ECB) with 24h cache & fallback
  useEffect(() => {
    let mounted = true;
    void getExchangeRates().then(rates => {
      if (mounted) setFxRates(rates);
    });
    return () => { mounted = false; };
  }, []);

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
          if (answer.plan) setPlan(answer.plan, false);
        }
      } else {
        const generated = await api.generateTrip(payload, controller.signal);
        if (!controller.signal.aborted) { setPlan(generated, false); setAssistantAnswer(''); }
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
        if (answer.plan) setPlan(answer.plan, false);
        setPendingConfirmation(null);
      }
    } catch { if (!controller.signal.aborted) setError('planConfirmError'); }
    finally { if (requestRef.current === controller) { requestRef.current = null; setLoading(false); } }
  }

  async function save() {
    if (!plan || session.state.status !== 'authenticated') return;
    setLoading(true); setError('');
    try { const stored = await api.saveTrip(plan, session.authorized); setPlan(stored, false); setSaved(await api.savedTrips(session.authorized)); }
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

  function handleClearDraft() {
    void clearActiveTrip();
    updatePlan(null);
    setRestoredOffline(false);
    setTripFeedback('');
  }

  const visits = useMemo(() => plan?.days.flatMap(day => day.visits) ?? [], [plan]);
  const roadCoordinates = useMemo(() => {
    const geom = plan?.route_geometry;
    if (!geom || geom.length < 2) return null;
    return geom
      .filter(pair => Array.isArray(pair) && pair.length === 2 && Number.isFinite(pair[0]) && Number.isFinite(pair[1]))
      .map(([latitude, longitude]) => ({ latitude, longitude }));
  }, [plan?.route_geometry]);
  const hasRoadGeometry = Boolean(roadCoordinates && roadCoordinates.length >= 2);
  const mapRegion = useMemo(
    () => computeRegion(hasRoadGeometry && roadCoordinates ? [...visits, ...roadCoordinates] : visits),
    [hasRoadGeometry, roadCoordinates, visits],
  );
  const money = (raw: number | string) => formatMoney(Number(raw), currency, lang, fxRates);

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

    <View style={styles.segmentedRow}>
      <Chip label={t('guided')} active={mode === 'guided'} onPress={() => setMode('guided')} icon="options-outline" />
      <Chip label={t('conversation')} active={mode === 'conversation'} onPress={() => setMode('conversation')} icon="chatbubbles-outline" />
    </View>

    {mode === 'conversation' ? <TextInput accessibilityLabel={t('tripPrompt')} placeholder={t('draftPrompt')} placeholderTextColor={colors.muted}
      value={message} onChangeText={value => { userEditedMessage.current = true; setMessage(value); }} multiline maxLength={1200}
      style={[styles.conversation, { textAlign: isRtl ? 'right' : 'left' }]} /> : null}

    <GlassCard style={styles.routeFormCard}>
      <View style={styles.labelRow}>
        <Ionicons name="navigate-outline" size={16} color={colors.copper} />
        <Text style={styles.label}>{t('originCity')}</Text>
      </View>
      <Picker aliases={cityAliases} options={['', ...cityOptions]} value={origin} select={setOrigin} />
      {origin ? <ScalePressable accessibilityRole="button" accessibilityLabel={t('swapCities')} onPress={swapCities} hitSlop={8} style={styles.swapBtn}>
        <Ionicons name="swap-vertical-outline" size={18} color={colors.green} />
        <Text style={styles.chipText}>{origin} ⇄ {destination}</Text>
      </ScalePressable> : null}
      <View style={styles.labelRow}>
        <Ionicons name="flag-outline" size={16} color={colors.green} />
        <Text style={styles.label}>{t('destinationCity')}</Text>
      </View>
      <Picker aliases={cityAliases} options={cityOptions} value={destination} select={setDestination} />
    </GlassCard>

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
      <Chip label={t('reducedMobility')} active={reducedMobility} onPress={() => setReducedMobility(v => !v)} icon="accessibility-outline" />
      <Chip label={t('preferFreeLabel')} active={preferFree} onPress={() => setPreferFree(v => !v)} icon="pricetag-outline" />
    </View>

    <ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={submit} disabled={loading} style={[styles.button, loading && styles.disabled]}>
      {loading ? <ActivityIndicator color={colors.white} /> : <><Ionicons name="sparkles-outline" size={18} color={colors.white}/><Text style={styles.buttonText}>{t('generate')}</Text></>}
    </ScalePressable>

    {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
    {assistantAnswer ? <FadeSlideIn distance={10}><GlassCard elevated={false}><Text accessibilityLiveRegion="polite" style={[styles.copy, /[\u0600-\u06ff]/.test(assistantAnswer) && styles.rtl]}>{assistantAnswer}</Text></GlassCard></FadeSlideIn> : null}
    {pendingConfirmation ? <ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={confirmModification} disabled={loading} style={[styles.button, loading && styles.disabled]}>
      <Text style={styles.buttonText}>{t('confirm')}</Text>
    </ScalePressable> : null}

    {plan ? <>
      {restoredOffline ? <FadeSlideIn delay={20} distance={8} style={styles.offlineBanner}>
        <View style={styles.offlineBannerLeft}>
          <Ionicons name="cloud-offline-outline" size={18} color={colors.copper} />
          <Text style={styles.offlineBannerText}>{t('offlineCachedTrip')}</Text>
        </View>
        <Pressable accessibilityRole="button" hitSlop={8} onPress={handleClearDraft} style={styles.clearDraftBtn}>
          <Ionicons name="close-circle-outline" size={20} color={colors.copper} />
        </Pressable>
      </FadeSlideIn> : null}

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
        <View style={styles.budgetHeader}>
          <View style={styles.labelRow}>
            <Ionicons name="wallet-outline" size={19} color={colors.green} />
            <Text style={styles.cardTitle}>{t('costs')}</Text>
          </View>
          <View accessibilityRole="tablist" accessibilityLabel={t('currencyLabel')} style={styles.currencyToggle}>
            {CURRENCIES.map(code => {
              const active = currency === code;
              return (
                <Pressable
                  key={code}
                  accessibilityRole="tab"
                  accessibilityState={{ selected: active }}
                  onPress={() => setCurrency(code)}
                  style={[styles.currencyPill, active && styles.currencyPillActive]}
                >
                  <Text style={[styles.currencyText, active && styles.currencyTextActive]}>{code}</Text>
                </Pressable>
              );
            })}
          </View>
        </View>
        <View style={styles.budgetMetrics}>
          <View style={styles.budgetMetric}>
            <Text style={styles.metricLabel}>{t('available')}</Text>
            <Text style={styles.metricValue}>{money(plan.budget.available_total)}</Text>
          </View>
          <View style={styles.budgetMetric}>
            <Text style={styles.metricLabel}>{t('known')}</Text>
            <Text style={styles.metricValue}>{money(plan.budget.payable_total)}</Text>
          </View>
          <View style={styles.budgetMetric}>
            <Text style={styles.metricLabel}>{t('provisional')}</Text>
            <Text style={[styles.metricValue, { color: colors.copper }]}>{money(plan.budget.remaining_known)}</Text>
          </View>
        </View>
        <Text style={styles.warning}>
          {plan.budget.unknown_categories.length.toLocaleString(lang)} {t('unknownCosts')}
        </Text>
        {currency !== 'MAD' ? (
          <View style={styles.fxDisclaimerRow}>
            <Ionicons name="information-circle-outline" size={14} color={colors.muted} />
            <Text style={styles.fxDisclaimer}>
              {fxRates.source === 'frankfurter_ecb' ? t('indicativeRateNote') : t('indicativeRateFallback')}
            </Text>
          </View>
        ) : null}
      </FadeSlideIn>

      {mapRegion ? <FadeSlideIn delay={140} distance={14} style={styles.mapFrame}>
        <MapView key={`${plan.route_summary?.origin ?? ''}-${plan.request.destination}-${visits.length}-${hasRoadGeometry ? 'road' : 'line'}`} userInterfaceStyle={colors.isDark ? 'dark' : 'light'} style={styles.map} initialRegion={mapRegion}>
          {hasRoadGeometry && roadCoordinates ? (
            <Polyline coordinates={roadCoordinates} strokeColor={colors.green} strokeWidth={4} />
          ) : visits.length >= 2 ? (
            <Polyline coordinates={visits} strokeColor={colors.copper} strokeWidth={3} lineDashPattern={[6, 4]} />
          ) : null}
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
        <View style={styles.mapLegend}>
          <Ionicons name={hasRoadGeometry ? 'car-outline' : 'git-commit-outline'} size={14} color={hasRoadGeometry ? colors.green : colors.copper} />
          <Text style={styles.mapLegendText}>
            {hasRoadGeometry ? t('roadRoute') : t('straight')}
          </Text>
        </View>
      </FadeSlideIn> : null}

      {plan.days.map((day, dayIdx) => <FadeSlideIn key={day.day} delay={Math.min(180 + dayIdx * 70, 400)} distance={16} style={styles.card}>
        <View style={styles.dayHeader}>
          <View style={styles.dayTitleRow}>
            <Text style={styles.cardTitle}>{t('dayLabel')} {day.day.toLocaleString(lang)}</Text>
            <AnimatedBadge label={`${day.visit_minutes.toLocaleString(lang)} ${t('minuteUnit')}`} tone="pale" />
          </View>
          {day.theme ? <Text style={styles.themeText}>{day.theme}</Text> : null}
          <Text style={styles.meta}>{day.straight_line_distance_km.toLocaleString(lang)} {t('straight')} · {day.visit_minutes.toLocaleString(lang)} {t('minutes')}</Text>
        </View>

        {day.weather ? <WeatherStrip weather={day.weather} /> : null}

        <View style={styles.timeline}>
          {day.visits.map((visit, i) => {
            const isLast = i === day.visits.length - 1;
            const isRoad = visit.from_previous?.distance_kind === 'road' && visit.from_previous.duration_minutes != null;
            return (
              <Link key={`${day.day}-${visit.place_id}-${i}`} href={{ pathname: '/places/[id]', params: { id: String(visit.place_id) } }} asChild>
                <Pressable accessibilityRole="link" style={styles.visit}>
                  <View style={styles.timelineRail}>
                    <View style={StyleSheet.flatten([styles.numberBadge, visit.segment === 'en_route' && styles.enRouteBadgeCircle])}>
                      <Text style={styles.numberText}>{i + 1}</Text>
                    </View>
                    {!isLast ? <View style={styles.railLine} /> : null}
                  </View>
                  <View style={styles.visitBody}>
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
                    {visit.from_previous ? (
                      <View style={styles.legRow}>
                        <Ionicons name={isRoad ? 'car-outline' : 'navigate-outline'} size={13} color={isRoad ? colors.green : colors.muted} />
                        <Text style={[styles.meta, isRoad && styles.roadMeta]}>
                          {t('previousStop')} · {visit.from_previous.distance_km.toLocaleString(lang)}{' '}
                          {isRoad ? t('roadDistanceUnit') : t('straight')} ·{' '}
                          {isRoad
                            ? t('estimatedTravelMin', visit.from_previous.duration_minutes ?? 0)
                            : t('unknownTime')}
                        </Text>
                      </View>
                    ) : null}
                  </View>
                  <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={17} color={colors.muted} style={{ marginTop: 6 }} />
                </Pressable>
              </Link>
            );
          })}
        </View>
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
        <Ionicons name="bookmark-outline" size={18} color={colors.white} />
        <Text style={styles.buttonText}>{plan.plan_id ? t('copyPlan') : t('keepPlan')}</Text>
      </ScalePressable> : <Text style={styles.copy}>{t('signInPlan')}</Text>}
      {session.state.status === 'authenticated' ? <View style={styles.chips}>
        {tripFeedback ? (
          <View style={styles.feedbackDone}>
            <Ionicons name="checkmark-circle-outline" size={16} color={colors.green} />
            <Text style={styles.meta}>{t('feedbackSent')}</Text>
          </View>
        ) : <>
          <Chip label={t('feedbackHelpful')} icon="thumbs-up-outline" active={false} onPress={() => void api.submitFeedback(
            { target_type: 'planner', target_ref: plan.plan_id ?? `${plan.request.destination}-${plan.request.days}d`, verdict: 'helpful' },
            session.authorized,
          ).then(() => setTripFeedback('helpful')).catch(() => setError('feedbackError'))} />
          <Chip label={t('feedbackInaccurate')} icon="thumbs-down-outline" active={false} onPress={() => void api.submitFeedback(
            { target_type: 'planner', target_ref: plan.plan_id ?? `${plan.request.destination}-${plan.request.days}d`, verdict: 'inaccurate' },
            session.authorized,
          ).then(() => setTripFeedback('inaccurate')).catch(() => setError('feedbackError'))} />
        </>}
      </View> : null}
    </> : null}

    {session.state.status === 'authenticated' ? <><ScalePressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={loadSaved} disabled={loading} style={[styles.chip, loading && styles.disabled]}>
      <Ionicons name="albums-outline" size={16} color={colors.green} />
      <Text style={styles.chipText}>{t('myPlans')}</Text></ScalePressable>
      {saved.map((item, index) => <FadeSlideIn key={item.plan_id ?? String(index)} delay={Math.min(index * 50, 200)} distance={10} style={styles.card}><Pressable accessibilityRole="button" style={styles.savedItem} onPress={() => setPlan(item, false)}>
        <Text style={styles.visitName}>{item.request.origin ? `${item.request.origin} → ` : ''}{item.request.destination} · {item.request.days.toLocaleString(lang)} {t('days')}</Text>
        <Text style={styles.meta}>{item.request.travelers.toLocaleString(lang)} {t('people')} · {money(item.budget.available_total)}</Text>
      </Pressable>{item.plan_id ? <Pressable accessibilityRole="button" style={styles.deleteButton} onPress={() => confirmRemoveSaved(item.plan_id!)}><Text style={styles.error}>{t('deletePlan')}</Text></Pressable> : null}</FadeSlideIn>)}</> : null}
  </Screen>;
}

function WeatherStrip({ weather }: { weather: DayWeather }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang } = useLocale();
  const precip = weather.precipitation_probability_pct;
  const label = lang === 'fr' && weather.label_fr ? weather.label_fr : t(weatherLabelKey(weather.condition));
  return (
    <View style={styles.weatherStrip}>
      <View style={styles.weatherMain}>
        <View style={styles.weatherIconCircle}>
          <Ionicons name={weatherIcon(weather.condition)} size={20} color={colors.green} />
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={styles.weatherLabel} numberOfLines={1}>{label}</Text>
          <Text style={styles.weatherTemp}>
            {Math.round(weather.temp_min_c)}°–{Math.round(weather.temp_max_c)}°C
          </Text>
        </View>
        {precip != null && Number.isFinite(precip) ? (
          <View style={styles.precipBadge}>
            <Ionicons name="water-outline" size={12} color={colors.green} />
            <Text style={styles.precipText}>{Math.round(precip)}%</Text>
          </View>
        ) : null}
      </View>
      {weather.advisory ? (
        <View style={styles.advisoryPill}>
          <Ionicons name="warning-outline" size={13} color={colors.copper} />
          <Text style={styles.advisoryText}>{weather.advisory}</Text>
        </View>
      ) : null}
    </View>
  );
}

function Chip({
  label,
  active,
  onPress,
  icon,
}: {
  label: string;
  active: boolean;
  onPress(): void;
  icon?: ComponentProps<typeof Ionicons>['name'];
}) {
  const colors = useColors();
  const styles = useStyles();
  return (
    <ScalePressable
      onPress={onPress}
      activeScale={0.96}
      hitSlop={4}
      accessibilityRole="button"
      accessibilityState={{ selected: active }}
      style={[styles.chip, active && styles.chipActive]}
    >
      {icon ? <Ionicons name={icon} size={15} color={active ? colors.white : colors.green} /> : null}
      <Text style={[styles.chipText, active && styles.chipTextActive]}>{label}</Text>
    </ScalePressable>
  );
}

function Field({ label, value, setValue }: { label: string; value: string; setValue(v: string): void }) {
  const colors = useColors(); const styles = useStyles(); const { isRtl } = useLocale();
  return <View style={styles.field}><Text style={styles.label}>{label}</Text><TextInput accessibilityLabel={label} placeholder={label} placeholderTextColor={colors.muted} keyboardType="number-pad" value={value} onChangeText={setValue} style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]} /></View>;
}

const useStyles = themed(colors => StyleSheet.create({
  eyebrow: { color: colors.copper, fontWeight: '800', fontSize: 11, letterSpacing: 1.4 },
  title: { fontFamily: editorial, fontSize: 34, color: colors.ink, letterSpacing: -0.6 },
  copy: { color: colors.muted, lineHeight: 21 },
  rtl: { textAlign: 'right', writingDirection: 'rtl' },
  label: { color: colors.ink, fontWeight: '700' },
  labelRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  segmentedRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  routeFormCard: { gap: 10 },
  swapBtn: { flexDirection: 'row', alignItems: 'center', alignSelf: 'flex-start', gap: 6, minHeight: 44, paddingHorizontal: 14, borderRadius: 14, backgroundColor: colors.pale },
  offlineBanner: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 14, backgroundColor: colors.warningBg, borderWidth: 1, borderColor: colors.line },
  offlineBannerLeft: { flexDirection: 'row', alignItems: 'center', gap: 8, flex: 1 },
  offlineBannerText: { color: colors.copper, fontSize: 13, fontWeight: '700', flexShrink: 1 },
  clearDraftBtn: { minHeight: 44, minWidth: 44, alignItems: 'center', justifyContent: 'center' },
  routeBanner: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 16, borderRadius: 20, backgroundColor: colors.green, elevation: 4, shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  routeBannerTitle: { color: colors.white, fontFamily: editorial, fontSize: 22 },
  routeBannerMeta: { color: colors.brandMarkIcon, fontSize: 13, fontWeight: '700' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44, justifyContent: 'center', paddingHorizontal: 13, paddingVertical: 9, borderRadius: 18, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  chipActive: { backgroundColor: colors.green, borderColor: colors.green },
  chipText: { color: colors.green, fontWeight: '600' },
  chipTextActive: { color: colors.white, fontWeight: '700' },
  row: { flexDirection: 'row', gap: 8 },
  field: { flex: 1, gap: 5 },
  input: { minHeight: 48, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, borderRadius: 14, paddingHorizontal: 12, color: colors.ink },
  conversation: { minHeight: 88, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, borderRadius: 16, padding: 14, color: colors.ink, textAlignVertical: 'top' },
  button: { minHeight: 52, borderRadius: 16, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8, elevation: 4, shadowColor: '#000', shadowOpacity: 0.14, shadowRadius: 10, shadowOffset: { width: 0, height: 4 } },
  buttonText: { color: colors.white, fontWeight: '800', fontSize: 15 },
  disabled: { opacity: .5 },
  error: { color: colors.danger, fontWeight: '600' },
  savedItem: { minHeight: 44, justifyContent: 'center', gap: 4 },
  deleteButton: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
  budget: { padding: 16, borderRadius: 20, backgroundColor: colors.pale, borderWidth: 1, borderColor: colors.line, gap: 12, elevation: 2, shadowColor: '#000', shadowOpacity: 0.05, shadowRadius: 10, shadowOffset: { width: 0, height: 3 } },
  budgetHeader: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  currencyToggle: { flexDirection: 'row', backgroundColor: colors.white, borderRadius: 14, borderWidth: 1, borderColor: colors.line, padding: 3, gap: 2 },
  currencyPill: { minHeight: 36, minWidth: 48, paddingHorizontal: 10, borderRadius: 11, alignItems: 'center', justifyContent: 'center' },
  currencyPillActive: { backgroundColor: colors.green },
  currencyText: { color: colors.green, fontSize: 12, fontWeight: '700' },
  currencyTextActive: { color: colors.white, fontWeight: '800' },
  budgetMetrics: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  budgetMetric: { flex: 1, minWidth: 92, backgroundColor: colors.white, borderRadius: 14, padding: 10, gap: 2, borderWidth: 1, borderColor: colors.line },
  metricLabel: { color: colors.muted, fontSize: 11, fontWeight: '700' },
  metricValue: { color: colors.ink, fontSize: 15, fontWeight: '800' },
  fxDisclaimerRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  fxDisclaimer: { color: colors.muted, fontSize: 11, flexShrink: 1 },
  mapFrame: { borderRadius: 22, overflow: 'hidden', borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white, elevation: 3, shadowColor: '#000', shadowOpacity: 0.08, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  map: { height: 272 },
  mapLegend: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 14, paddingVertical: 9, backgroundColor: colors.white, borderTopWidth: 1, borderColor: colors.line },
  mapLegendText: { color: colors.muted, fontSize: 12, fontWeight: '700' },
  card: { padding: 16, borderRadius: 22, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line, gap: 12, elevation: 3, shadowColor: '#000', shadowOpacity: 0.06, shadowRadius: 12, shadowOffset: { width: 0, height: 4 } },
  dayHeader: { gap: 4 },
  dayTitleRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  cardTitle: { fontFamily: editorial, fontSize: 23, color: colors.ink },
  themeText: { color: colors.copper, fontWeight: '700', fontSize: 13 },
  weatherStrip: { padding: 12, borderRadius: 16, backgroundColor: colors.pale, gap: 8, borderWidth: 1, borderColor: colors.line },
  weatherMain: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  weatherIconCircle: { width: 38, height: 38, borderRadius: 12, backgroundColor: colors.white, alignItems: 'center', justifyContent: 'center' },
  weatherLabel: { color: colors.ink, fontSize: 13, fontWeight: '700' },
  weatherTemp: { color: colors.green, fontSize: 14, fontWeight: '800' },
  precipBadge: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 9, paddingVertical: 5, borderRadius: 10, backgroundColor: colors.white },
  precipText: { color: colors.green, fontSize: 12, fontWeight: '800' },
  advisoryPill: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 10, backgroundColor: colors.warningBg },
  advisoryText: { color: colors.copper, fontSize: 12, fontWeight: '700', flexShrink: 1 },
  timeline: { gap: 0 },
  visit: { minHeight: 52, flexDirection: 'row', gap: 12, paddingVertical: 8 },
  timelineRail: { alignItems: 'center', width: 28 },
  railLine: { flex: 1, width: 2, backgroundColor: colors.pale, marginTop: 4, marginBottom: -8, borderRadius: 1 },
  visitBody: { flex: 1, gap: 4, paddingBottom: 8, borderBottomWidth: StyleSheet.hairlineWidth, borderColor: colors.line },
  numberBadge: { backgroundColor: colors.green, width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  enRouteBadgeCircle: { backgroundColor: colors.copper },
  numberText: { color: colors.white, fontSize: 12, fontWeight: '800' },
  badgeRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 6 },
  enRoutePill: { fontSize: 10, fontWeight: '800', color: colors.white, backgroundColor: colors.copper, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8, overflow: 'hidden' },
  slotPill: { fontSize: 10, fontWeight: '700', color: colors.green, backgroundColor: colors.pale, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 8, overflow: 'hidden' },
  highlightPill: { fontSize: 10, fontWeight: '700', color: colors.copper, backgroundColor: colors.warningBg, paddingHorizontal: 7, paddingVertical: 3, borderRadius: 7, overflow: 'hidden' },
  legRow: { flexDirection: 'row', alignItems: 'center', gap: 5, marginTop: 2 },
  meta: { color: colors.muted, fontSize: 12, lineHeight: 18 },
  roadMeta: { color: colors.green, fontWeight: '700' },
  visitName: { color: colors.ink, fontWeight: '700', fontSize: 16 },
  warning: { color: colors.copper, lineHeight: 20, fontSize: 13 },
  feedbackDone: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44 },
}));
