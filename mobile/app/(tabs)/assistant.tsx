import { useLocale } from '../../src/ui/Locale';
import { Link } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { Alert, FlatList, KeyboardAvoidingView, Linking, Platform, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../src/services/api';
import { useSession } from '../../src/services/SessionProvider';
import { questionSuggestions } from '../../src/services/assistant';
import { appendStable, assistantError } from '../../src/services/assistantConversation';
import { activeTrip, setActiveTrip } from '../../src/services/tripSession';
import type { AssistantConversation } from '../../src/types/api';
import { FadeSlideIn, TypingDots } from '../../src/ui/Motion';
import { editorial, useColors, themed } from '../../src/ui/theme';

type Message = { id: string; role: 'user'; text: string } |
  { id: string; role: 'assistant'; data: AssistantConversation; confirmationText?: string };
const isArabic = (value: string) => /[\u0600-\u06ff]/.test(value);
export default function AssistantScreen() {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const session = useSession();
  const [messages, setMessages] = useState<Message[]>([]), [text, setText] = useState('');
  const [feedbackSent, setFeedbackSent] = useState<Record<string, 'helpful' | 'inaccurate'>>({});
  const [loading, setLoading] = useState(false), [error, setError] = useState('');
  const active = useRef<AbortController | null>(null), list = useRef<FlatList<Message>>(null), sequence = useRef(0);
  const conversationId = useRef(`${Date.now()}-${Math.random().toString(36).slice(2)}`);
  const busy = useRef(false), failed = useRef<string | null>(null), context = useRef<Record<string, unknown>>({});
  const messageId = (role: 'user' | 'assistant') => `${conversationId.current}-${role}-${++sequence.current}`;
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => { if (messages.length) requestAnimationFrame(() => list.current?.scrollToEnd({ animated: true })); }, [messages, loading]);
  const send = async (suggestion?: string, append = true, confirmation = false) => {
    const question = (suggestion ?? text).trim();
    if (!question || busy.current) return;
    busy.current = true;
    if (append) {
      setText('');
      const message: Message = { id: messageId('user'), role: 'user', text: question };
      setMessages(current => appendStable(current, message));
    }
    setError('');
    const request = new AbortController(); active.current = request; setLoading(true);
    try {
      const plan = activeTrip();
      const data = await api.assistantConversation({ message: question, language: lang, state: context.current,
        draft: plan?.request, confirmation }, request.signal);
      if (!request.signal.aborted) {
        context.current = data.state;
        if (data.planner?.plan) setActiveTrip(data.planner.plan);
        failed.current = null;
        if (session.state.status === 'authenticated') {
          void api.recordHistory({ kind: data.kind, summary: question.slice(0, 300) }, session.authorized).catch(() => undefined);
        }
        const message: Message = { id: messageId('assistant'), role: 'assistant', data,
          confirmationText: data.planner?.requires_confirmation ? question : undefined };
        setMessages(current => appendStable(
          confirmation ? current.map(item => item.role === 'assistant' && item.confirmationText
            ? { ...item, confirmationText: undefined } : item) : current,
          message));
      }
    } catch (cause) {
      if (!request.signal.aborted) { failed.current = question; setError(assistantError(cause)); }
    } finally {
      if (active.current === request) { active.current = null; busy.current = false; setLoading(false); }
    }
  };
  const reset = () => { active.current?.abort(); active.current = null; busy.current = false; failed.current = null;
    context.current = {}; setActiveTrip(null); conversationId.current = `${Date.now()}-${Math.random().toString(36).slice(2)}`; sequence.current = 0;
    setMessages([]); setError(''); setLoading(false); };
  const cancel = () => { active.current?.abort(); active.current = null; busy.current = false; setLoading(false); };
  return <SafeAreaView style={[styles.root, { direction: isRtl ? 'rtl' : 'ltr' }]} edges={['top', 'left', 'right']}><KeyboardAvoidingView style={styles.flex}
    behavior={Platform.OS === 'ios' ? 'padding' : 'height'} keyboardVerticalOffset={4}>
    <View style={styles.header}><View style={styles.flex}><Text style={styles.eyebrow}>{t('chat')}</Text>
      <Text accessibilityRole="header" style={styles.heading}>{t('assistant')}</Text></View>
      {loading ? <Pressable accessibilityRole="button" style={styles.headerAction} onPress={cancel}><Text style={styles.new}>{t('cancel')}</Text></Pressable> : null}
      <Pressable accessibilityRole="button" style={styles.headerAction} onPress={reset} disabled={!messages.length && !loading}
        accessibilityState={{ disabled: !messages.length && !loading }}><Text style={StyleSheet.flatten([styles.new, (!messages.length && !loading) && styles.disabled])}>{t('newChat')}</Text></Pressable></View>
    <FlatList ref={list} data={messages} keyExtractor={item => item.id} renderItem={({ item }) => <Bubble item={item}
      confirm={item.role === 'assistant' && item.confirmationText ? () => void send(item.confirmationText, false, true) : undefined}
      onFeedback={session.state.status === 'authenticated' && item.role === 'assistant' ? (verdict) => {
        void api.submitFeedback({ target_type: item.data.kind, target_ref: item.id.slice(0, 120), verdict }, session.authorized)
          .then(() => setFeedbackSent(curr => ({ ...curr, [item.id]: verdict })))
          .catch(() => setError('feedbackError'));
      } : undefined}
      sentVerdict={feedbackSent[item.id]} />}
      contentContainerStyle={styles.list} keyboardShouldPersistTaps="handled" ListEmptyComponent={<View style={styles.empty}>
        <Text style={styles.intro}>{t('chatIntro')}</Text>
        <View style={styles.suggestions}>{questionSuggestions.map(tip => t(tip)).map(question => <Pressable key={question} accessibilityRole="button"
          style={styles.suggestion} onPress={() => void send(question)}><Text style={styles.suggestionText}>{question}</Text></Pressable>)}</View>
        <Link href="/travel" asChild><Pressable accessibilityRole="link" style={styles.linkAction}><Text style={styles.travel}>{t('directories')}</Text></Pressable></Link>
        <Link href="/trip" asChild><Pressable accessibilityRole="link" style={styles.linkAction}><Text style={styles.travel}>{t('planLink')}</Text></Pressable></Link>
      </View>} ListFooterComponent={<>{loading ? <FadeSlideIn distance={8} style={styles.typingWrap}><TypingDots /><Text accessibilityLiveRegion="polite" style={styles.loading}>{t('looking')}</Text></FadeSlideIn> : null}
        {error ? <View style={styles.error}><Text style={styles.errorText}>{t(error)}</Text><Pressable accessibilityRole="button" style={styles.linkAction} disabled={loading} onPress={() => void send(failed.current ?? lastUserText(messages), false)}>
          <Text style={styles.retry}>{t('retry')}</Text></Pressable></View> : null}</>} />
    <View style={styles.composer}><TextInput accessibilityLabel={t('chatQuestion')} value={text} onChangeText={setText}
      placeholder={t('ask')} placeholderTextColor={colors.muted} multiline maxLength={1200}
      style={StyleSheet.flatten([styles.input, (isRtl || isArabic(text)) && styles.rtl])}
      onSubmitEditing={() => void send()} blurOnSubmit={false} />
      <Pressable accessibilityRole="button" disabled={!text.trim() || loading} accessibilityState={{ disabled: !text.trim() || loading }}
        onPress={() => void send()} style={StyleSheet.flatten([styles.send, (!text.trim() || loading) && styles.disabled])}><Text style={styles.sendText}>{t('send')}</Text></Pressable></View>
  </KeyboardAvoidingView></SafeAreaView>;
}

function lastUserText(messages: Message[]) {
  for (let index = messages.length - 1; index >= 0; index--) {
    const message = messages[index];
    if (message?.role === 'user') return message.text;
  }
  return '';
}

function Bubble({ item, confirm, onFeedback, sentVerdict }: {
  item: Message;
  confirm?: () => void;
  onFeedback?: (verdict: 'helpful' | 'inaccurate') => void;
  sentVerdict?: 'helpful' | 'inaccurate';
}) {
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  if (item.role === 'user') return <FadeSlideIn distance={12} duration={240} style={styles.user}><Text style={StyleSheet.flatten([styles.userText, (isRtl || isArabic(item.text)) && styles.rtl])}>{item.text}</Text></FadeSlideIn>;
  const response = item.data, data = response.rag, planner = response.planner;
  const rtl = data?.language === 'ar' || (!data && (isRtl || isArabic(planner?.answer ?? '')));
  return <FadeSlideIn distance={14} duration={280} style={styles.assistant}><Text style={StyleSheet.flatten([styles.answer, rtl && styles.rtl])}>{data?.answer ?? planner?.answer}</Text>
    {data && data.generation_mode !== 'llm' ? <Text style={styles.mode}>{data.generation_mode === 'extractive' ? t('extractiveReply') : t('replyLimited')}</Text> : null}
    {[...new Map((data?.citations ?? []).map(citation => [citation.place_id, citation])).values()].map(citation =>
      <Link key={citation.place_id} href={{ pathname: '/places/[id]', params: { id: String(citation.place_id) } }} asChild>
        <Pressable accessibilityRole="link" style={styles.source}><Text style={styles.sourceText}>{t('citedPlaceSource', citation.id)}</Text></Pressable></Link>)}
    {(data?.sources ?? []).map((source, index) => source.url && /^https?:\/\/[^\s/]+/i.test(source.url) ? <Pressable key={`${source.type}-${source.url}-${index}`}
      accessibilityRole="link" style={styles.source} onPress={() => void Linking.openURL(source.url!).catch(() => Alert.alert(t('sourceUnavailable'), t('cannotLink')))}><Text style={styles.meta} numberOfLines={2}>
        {source.title ?? source.type} · {t('openSource')}</Text></Pressable> : <Text key={`${source.type}-${index}`} style={styles.meta}>{source.title ?? source.type}</Text>)}
    {(data?.recommended_places ?? []).map(place => <Link key={place.place_id}
      href={{ pathname: '/places/[id]', params: { id: String(place.place_id) } }} asChild><Pressable accessibilityRole="link" style={styles.source}>
        <Text style={styles.sourceText}>{place.name}</Text></Pressable></Link>)}
    {data?.limitations.length ? <Text style={styles.warning}>{t('limitationsLabel')} {data.limitations.join(', ')}</Text> : null}
    {planner?.missing_fields.length ? <Text style={styles.warning}>{t('missingInfoLabel')} {planner.missing_fields.join(', ')}</Text> : null}
    {confirm ? <Pressable accessibilityRole="button" style={styles.source} onPress={confirm}><Text style={styles.sourceText}>{t('confirm')}</Text></Pressable> : null}
    {planner?.plan ? <Link href="/trip" asChild><Pressable accessibilityRole="link" style={styles.source}><Text style={styles.sourceText}>{t('viewTrip')}</Text></Pressable></Link> : null}
    {onFeedback ? <View style={styles.feedbackRow}>
      {sentVerdict ? <Text style={styles.meta}>{t('feedbackSent')}</Text> : <>
        <Pressable accessibilityRole="button" style={styles.feedbackBtn} onPress={() => onFeedback('helpful')}><Text style={styles.meta}>👍 {t('feedbackHelpful')}</Text></Pressable>
        <Pressable accessibilityRole="button" style={styles.feedbackBtn} onPress={() => onFeedback('inaccurate')}><Text style={styles.meta}>👎 {t('feedbackInaccurate')}</Text></Pressable>
      </>}
    </View> : null}
  </FadeSlideIn>;
}
const useStyles = themed(colors => StyleSheet.create({ root: { flex: 1, backgroundColor: colors.canvas }, flex: { flex: 1 }, header: { flexDirection: 'row', alignItems: 'center',
  paddingHorizontal: 18, paddingVertical: 10, borderBottomWidth: 1, borderColor: colors.line }, eyebrow: { color: colors.copper, fontSize: 10, fontWeight: '800', letterSpacing: 1.6 },
  heading: { color: colors.ink, fontFamily: editorial, fontSize: 29 }, headerAction: { minHeight: 44, minWidth: 44, justifyContent: 'center', alignItems: 'center', paddingHorizontal: 6 },
  new: { color: colors.green, fontWeight: '800' }, linkAction: { minHeight: 44, justifyContent: 'center' }, list: { padding: 16, gap: 12, flexGrow: 1 },
  empty: { gap: 15 }, intro: { color: colors.ink, fontSize: 17, lineHeight: 25 }, suggestions: { gap: 8 }, suggestion: { minHeight: 44, justifyContent: 'center', padding: 13, borderRadius: 15, backgroundColor: colors.white,
  borderWidth: 1, borderColor: colors.line }, suggestionText: { color: colors.green, fontWeight: '700' }, travel: { color: colors.copper, fontWeight: '800' },
  user: { alignSelf: 'flex-end', maxWidth: '85%', padding: 13, borderRadius: 18, borderBottomEndRadius: 5, backgroundColor: colors.green }, userText: { color: colors.white, lineHeight: 22 },
  assistant: { alignSelf: 'stretch', padding: 15, gap: 9, borderRadius: 18, borderBottomStartRadius: 5, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  answer: { color: colors.ink, lineHeight: 24, fontSize: 16 }, rtl: { textAlign: 'right', writingDirection: 'rtl' }, mode: { color: colors.copper, fontSize: 12, fontWeight: '700' },
  source: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 11, borderRadius: 11, backgroundColor: colors.pale }, sourceText: { color: colors.green, fontWeight: '800' },
  feedbackRow: { flexDirection: 'row', gap: 10, paddingTop: 4 }, feedbackBtn: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 12, borderRadius: 11, borderWidth: 1, borderColor: colors.line },
  meta: { color: colors.muted, fontSize: 12 }, warning: { color: colors.copper, fontSize: 12, lineHeight: 18 }, loading: { color: colors.muted, paddingVertical: 6 },
  typingWrap: { flexDirection: 'row', alignItems: 'center', gap: 6, alignSelf: 'flex-start', paddingHorizontal: 14, paddingVertical: 6, borderRadius: 16, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  error: { padding: 13, gap: 8, borderRadius: 15, backgroundColor: colors.warningBg }, errorText: { color: colors.ink }, retry: { color: colors.green, fontWeight: '800' },
  composer: { flexDirection: 'row', alignItems: 'flex-end', gap: 8, padding: 10, borderTopWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  input: { flex: 1, maxHeight: 110, minHeight: 44, padding: 11, borderRadius: 14, backgroundColor: colors.canvas, color: colors.ink }, send: { minHeight: 44, justifyContent: 'center',
  paddingHorizontal: 14, borderRadius: 14, backgroundColor: colors.green }, sendText: { color: colors.white, fontWeight: '800' }, disabled: { opacity: .45 } }));
