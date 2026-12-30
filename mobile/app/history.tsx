import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '../src/services/api';
import { useSession } from '../src/services/SessionProvider';
import type { FeedbackSummary, HistoryEntry } from '../src/types/api';
import { useLocale } from '../src/ui/Locale';
import { Heading, Screen } from '../src/ui/Screen';
import { themed } from '../src/ui/theme';

export default function HistoryScreen() {
  const styles = useStyles();
  const { t, lang } = useLocale();
  const session = useSession();
  const [items, setItems] = useState<HistoryEntry[]>([]);
  const [summary, setSummary] = useState<FeedbackSummary | null>(null);
  const [error, setError] = useState('');

  async function load() {
    setError('');
    try {
      const [hist, stats] = await Promise.all([
        session.state.status === 'authenticated' ? api.history(session.authorized) : Promise.resolve([]),
        api.feedbackSummary(),
      ]);
      setItems(hist);
      setSummary(stats);
    } catch {
      setError('feedbackError');
    }
  }

  useEffect(() => { void load(); }, [session.state.status]);

  async function remove(id: string) {
    try {
      await api.deleteHistory(id, session.authorized);
      setItems(current => current.filter(entry => entry.id !== id));
    } catch {
      setError('feedbackError');
    }
  }

  return <Screen top={false}>
    <Heading eyebrow="SMARTTOURISM V2" title={t('historyTitle')} />
    {summary ? <View style={styles.card}>
      <Text style={styles.cardTitle}>{t('feedbackStats')}</Text>
      <Text style={styles.meta}>
        {summary.total.toLocaleString(lang)} · {Math.round(summary.helpful_rate * 100)}% {t('feedbackHelpful')}
        {summary.average_rating != null ? ` · ${summary.average_rating.toFixed(1)}/5` : ''}
      </Text>
    </View> : null}
    {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
    {!items.length ? <Text style={styles.meta}>{t('historyEmpty')}</Text> : items.map(entry => (
      <View key={entry.id} style={styles.card}>
        <Text style={styles.itemTitle}>{entry.summary}</Text>
        <Text style={styles.meta}>{entry.kind} · {new Date(entry.created_at).toLocaleString(lang)}</Text>
        {session.state.status === 'authenticated' ? (
          <Pressable accessibilityRole="button" style={styles.action} onPress={() => void remove(entry.id)}>
            <Text style={styles.error}>{t('clearEntry')}</Text>
          </Pressable>
        ) : null}
      </View>
    ))}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  card: { backgroundColor: colors.white, padding: 15, borderRadius: 16, borderColor: colors.line, borderWidth: 1, gap: 6 },
  cardTitle: { color: colors.ink, fontWeight: '800', fontSize: 16 },
  itemTitle: { color: colors.ink, fontWeight: '700', fontSize: 15 },
  meta: { color: colors.muted, fontSize: 13 },
  error: { color: colors.danger, fontWeight: '700' },
  action: { minHeight: 44, justifyContent: 'center', alignSelf: 'flex-start' },
}));
