import { useLocale } from '../../src/ui/Locale';
import { Picker } from "../../src/ui/Picker";
import { Link } from 'expo-router';
import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import MapView, { Marker } from 'react-native-maps';
import { api } from '../../src/services/api';
import { ApiError } from '../../src/services/http';
import type { TripInput, TripPlan } from '../../src/types/api';
import { Screen } from '../../src/ui/Screen';
import { editorial, useColors, themed } from '../../src/ui/theme';
import { activeTrip, setActiveTrip } from '../../src/services/tripSession';
import { useSession } from '../../src/services/SessionProvider';
import { useRequest } from '../../src/services/useRequest';

const cities = ['Marrakech', 'Rabat', 'Casablanca', 'Fès', 'Tanger', 'Agadir', 'Meknès', 'Chefchaouen', 'Essaouira', 'Ouarzazate'];
const categories = ['Monument historique', 'Musée', 'Jardin', 'Montagne'];

export default function TripScreen() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const session = useSession();
  const [destination, setDestination] = useState('Marrakech');
  const filters = useRequest(api.catalogueFilters);
  const [days, setDays] = useState('2');
  const [travelers, setTravelers] = useState('1');
  const [budget, setBudget] = useState('2000');
  const [interest, setInterest] = useState<string[]>([]);
  const [pace, setPace] = useState<'slow' | 'balanced' | 'active'>('balanced');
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
  async function submit() {
    const duration = Number(days), count = Number(travelers), amount = Number(budget);
    if (!Number.isInteger(duration) || duration < 1 || duration > 10 || !Number.isInteger(count) || count < 1 ||
        !Number.isFinite(amount) || amount <= 0) { setError('badBudget'); return; }
    const payload: TripInput = { destination, days: duration, travelers: count, interests: interest, pace,
      mobility: 'standard', transport: 'unknown', available_hours_per_day: 8, include_place_ids: [], avoid_place_ids: [],
      budget: { budget: amount, scope: 'total', currency: 'MAD', travelers: count, days: duration,
        comfort: 'standard', prefer_free: false,
        costs: [{ category: 'accommodation', pricing: 'unknown' }, { category: 'intercity_transport', pricing: 'unknown' },
          { category: 'local_transport', pricing: 'unknown' }, { category: 'food', pricing: 'unknown' },
          { category: 'activities', pricing: 'unknown' }] } };
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setLoading(true); setError('');
    try {
      if (mode === 'conversation') { const answer = await api.plannerConversation(message, payload, false, controller.signal, lang);
        if (!controller.signal.aborted) { setAssistantAnswer(answer.answer);
          setPendingConfirmation(answer.requires_confirmation ? { message, draft: payload } : null); if (answer.plan) setPlan(answer.plan); } }
      else { const generated = await api.generateTrip(payload, controller.signal);
        if (!controller.signal.aborted) { setPlan(generated); setAssistantAnswer(''); } }
    } catch { if (!controller.signal.aborted) setError('plannerError'); }
    finally { if (requestRef.current === controller) { requestRef.current = null; setLoading(false); } }
  }
  async function confirmModification() {
    if (!pendingConfirmation || loading) return;
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setLoading(true); setError('');
    try { const answer = await api.plannerConversation(pendingConfirmation.message, pendingConfirmation.draft, true, controller.signal, lang);
      if (!controller.signal.aborted) { setAssistantAnswer(answer.answer); if (answer.plan) setPlan(answer.plan); setPendingConfirmation(null); }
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
  const visits = plan?.days.flatMap(day => day.visits) ?? [];
  const firstVisit = visits[0];
  return <Screen top={false}>
    <Text style={styles.eyebrow}>{t('planner')}</Text>
    <Text accessibilityRole="header" style={styles.title}>{t('planTitle')}</Text>
    <Text style={styles.copy}>{t('missingPrices')}</Text>
    <View style={styles.chips}><Chip label={t('guided')} active={mode === 'guided'} onPress={() => setMode('guided')} /><Chip label={t('conversation')} active={mode === 'conversation'} onPress={() => setMode('conversation')} /></View>
    {mode === 'conversation' ? <TextInput accessibilityLabel={t('tripPrompt')} placeholder={t('draftPrompt')} placeholderTextColor={colors.muted}
      value={message} onChangeText={value => { userEditedMessage.current = true; setMessage(value); }} multiline maxLength={1200}
      style={[styles.conversation, { textAlign: isRtl ? 'right' : 'left' }]} /> : null}
    <Picker aliases={(filters.state.status === 'loaded' ? filters.state.data.city_aliases : undefined)}
      options={filters.state.status === 'loaded' ? filters.state.data.cities : cities}
      value={destination} select={setDestination} />
    <View style={styles.row}><Field label={t('days')} value={days} setValue={setDays} /><Field label={t('people')} value={travelers} setValue={setTravelers} /><Field label={t('budget')} value={budget} setValue={setBudget} /></View>
    <Text style={styles.label}>{t('pace')}</Text><View style={styles.chips}>{(['slow', 'balanced', 'active'] as const).map(value => <Chip key={value} label={{ slow: t('slow'), balanced: t('balanced'), active: t('active') }[value]} active={pace === value} onPress={() => setPace(value)} />)}</View>
    <Text style={styles.label}>{t('interests')}</Text><View style={styles.chips}>{categories.map(value => <Chip key={value} label={t(value)} active={interest.includes(value)} onPress={() => setInterest(current => current.includes(value) ? current.filter(x => x !== value) : [...current, value])} />)}</View>
    <Pressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={submit} disabled={loading} style={[styles.button, loading && styles.disabled]}>{loading ? <ActivityIndicator color={colors.white} /> : <><Ionicons name="sparkles-outline" size={18} color={colors.white}/><Text style={styles.buttonText}>{t('generate')}</Text></>}</Pressable>
    {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
    {assistantAnswer ? <Text accessibilityLiveRegion="polite" style={[styles.copy, /[\u0600-\u06ff]/.test(assistantAnswer) && styles.rtl]}>{assistantAnswer}</Text> : null}
    {pendingConfirmation ? <Pressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={confirmModification} disabled={loading} style={[styles.button, loading && styles.disabled]}>
      <Text style={styles.buttonText}>{t('confirm')}</Text></Pressable> : null}
    {plan ? <>
      <View style={styles.budget}><Text style={styles.cardTitle}>{t('costs')}</Text><Text style={styles.copy}>{t('available')} · {Number(plan.budget.available_total).toLocaleString(lang)} {t('madUnit')} · {t('known')} · {Number(plan.budget.payable_total).toLocaleString(lang)} {t('madUnit')}</Text><Text style={styles.warning}>{t('provisional')} · {Number(plan.budget.remaining_known).toLocaleString(lang)} {t('madUnit')} · {plan.budget.unknown_categories.length.toLocaleString(lang)} {t('unknownCosts')}</Text></View>
      {firstVisit ? <MapView key={`${plan.request.destination}-${firstVisit.place_id}`} userInterfaceStyle={colors.isDark ? 'dark' : 'light'} style={styles.map} initialRegion={{ latitude: firstVisit.latitude, longitude: firstVisit.longitude, latitudeDelta: .25, longitudeDelta: .25 }}>{visits.map((visit, index) => <Marker key={`${visit.place_id}-${index}`} coordinate={visit} title={`${index + 1}. ${visit.name}`} />)}</MapView> : null}
      {plan.days.map(day => <View key={day.day} style={styles.card}><Text style={styles.cardTitle}>{t('dayLabel')} {day.day.toLocaleString(lang)}</Text><Text style={styles.meta}>{day.straight_line_distance_km.toLocaleString(lang)} {t('straight')} · {day.visit_minutes.toLocaleString(lang)} {t('minutes')}</Text>{day.visits.map((visit, i) => <Link key={visit.place_id} href={{ pathname: '/places/[id]', params: { id: String(visit.place_id) } }} asChild><Pressable accessibilityRole="link" style={styles.visit}><View style={styles.numberBadge}><Text style={styles.numberText}>{i + 1}</Text></View><View style={{ flex: 1 }}><Text style={styles.visitName}>{visit.name}</Text><Text style={styles.meta}>{t(visit.category)} · {t('duration')} {visit.visit_minutes.toLocaleString(lang)} {t('minuteUnit')}</Text>{visit.from_previous ? <Text style={styles.meta}>{t('previousStop')} · {visit.from_previous.distance_km.toLocaleString(lang)} {t('straight')} · {t('unknownTime')}</Text> : null}</View></Pressable></Link>)}</View>)}
      {plan.warnings.map(text => <Text key={text} style={styles.warning}>• {text}</Text>)}
      {session.state.status === 'authenticated' ? <Pressable accessibilityRole="button" accessibilityState={{ disabled: loading, busy: loading }} onPress={save} disabled={loading} style={[styles.button, loading && styles.disabled]}>
        <Text style={styles.buttonText}>{plan.plan_id ? t('copyPlan') : t('keepPlan')}</Text></Pressable> :
        <Text style={styles.copy}>{t('signInPlan')}</Text>}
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
        <Text style={styles.visitName}>{item.request.destination} · {item.request.days.toLocaleString(lang)} {t('days')}</Text>
        <Text style={styles.meta}>{item.request.travelers.toLocaleString(lang)} {t('people')} · {Number(item.budget.available_total).toLocaleString(lang)} {t('madUnit')}</Text>
      </Pressable>{item.plan_id ? <Pressable accessibilityRole="button" style={styles.deleteButton} onPress={() => confirmRemoveSaved(item.plan_id!)}><Text style={styles.error}>{t('deletePlan')}</Text></Pressable> : null}</View>)}</> : null}
  </Screen>;
}

function Chip({ label, active, onPress }: { label: string; active: boolean; onPress(): void }) {
  const styles = useStyles(); return <Pressable onPress={onPress} accessibilityRole="button" accessibilityState={{ selected: active }} style={[styles.chip, active && styles.chipActive]}><Text style={[styles.chipText, active && styles.chipTextActive]}>{label}</Text></Pressable>; }
function Field({ label, value, setValue }: { label: string; value: string; setValue(v: string): void }) {
  const colors = useColors(); const styles = useStyles(); const { isRtl } = useLocale();
  return <View style={styles.field}><Text style={styles.label}>{label}</Text><TextInput accessibilityLabel={label} placeholder={label} placeholderTextColor={colors.muted} keyboardType="number-pad" value={value} onChangeText={setValue} style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]} /></View>; }
const useStyles = themed(colors => StyleSheet.create({ eyebrow:{color:colors.copper,fontWeight:'800',fontSize:11,letterSpacing:1},title:{fontFamily:editorial,fontSize:34,color:colors.ink},copy:{color:colors.muted,lineHeight:21},rtl:{textAlign:'right',writingDirection:'rtl'},label:{color:colors.ink,fontWeight:'700',marginTop:4},chips:{flexDirection:'row',flexWrap:'wrap',gap:8},chip:{minHeight:44,justifyContent:'center',paddingHorizontal:12,paddingVertical:9,borderRadius:18,borderWidth:1,borderColor:colors.line,backgroundColor:colors.white},chipActive:{backgroundColor:colors.green},chipText:{color:colors.green},chipTextActive:{color:colors.white},row:{flexDirection:'row',gap:8},field:{flex:1,gap:5},input:{minHeight:44,backgroundColor:colors.white,borderWidth:1,borderColor:colors.line,borderRadius:12,padding:10,color:colors.ink},conversation:{minHeight:80,backgroundColor:colors.white,borderWidth:1,borderColor:colors.line,borderRadius:14,padding:12,color:colors.ink,textAlignVertical:'top'},button:{minHeight:52,borderRadius:15,backgroundColor:colors.green,alignItems:'center',justifyContent:'center',flexDirection:'row',gap:8},buttonText:{color:colors.white,fontWeight:'800'},disabled:{opacity:.5},error:{color:colors.danger},savedItem:{minHeight:44,justifyContent:'center',gap:4},deleteButton:{minHeight:44,justifyContent:'center',alignSelf:'flex-start'},budget:{padding:15,borderRadius:17,backgroundColor:colors.pale,gap:6},map:{height:260,borderRadius:18},card:{padding:15,borderRadius:18,backgroundColor:colors.white,borderWidth:1,borderColor:colors.line,gap:10},cardTitle:{fontFamily:editorial,fontSize:23,color:colors.ink},meta:{color:colors.muted,fontSize:12,lineHeight:18},visit:{minHeight:44,flexDirection:'row',gap:10,paddingTop:9,borderTopWidth:1,borderColor:colors.line},numberBadge:{backgroundColor:colors.copper,width:24,height:24,borderRadius:12,alignItems:'center',justifyContent:'center'},numberText:{color:colors.white,fontSize:12,fontWeight:'800'},visitName:{color:colors.ink,fontWeight:'700'},warning:{color:colors.copper,lineHeight:20} }));
