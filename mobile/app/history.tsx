import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { api } from '../src/services/api';
import { useSession } from '../src/services/SessionProvider';
import type { FeedbackSummary, HistoryEntry } from '../src/types/api';
import { useLocale } from '../src/ui/Locale';
import { AnimatedBadge, FadeSlideIn, GlassCard } from '../src/ui/Motion';
import { Heading, Screen } from '../src/ui/Screen';
import { editorial, useColors, themed } from '../src/ui/theme';

export default function HistoryScreen() {
  const colors = useColors();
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
    <FadeSlideIn delay={0} distance={10}>
      <Heading eyebrow="SMARTTOURISM V2" title={t('historyTitle')} />
    </FadeSlideIn>
    {summary ? (
      <FadeSlideIn delay={60} distance={12}>
        <GlassCard style={styles.statsCard}>
          <View style={styles.statsHeader}>
            <Ionicons name="analytics-outline" size={20} color={colors.green} />
            <Text style={styles.cardTitle}>{t('feedbackStats')}</Text>
          </View>
          <View style={styles.metricsRow}>
            <View style={styles.metricBox}>
              <Text style={styles.metricValue}>{summary.total.toLocaleString(lang)}</Text>
              <Text style={styles.metricLabel}>{t('units')}</Text>
            </View>
            <View style={styles.metricBox}>
              <Text style={[styles.metricValue, { color: colors.green }]}>{Math.round(summary.helpful_rate * 100)}%</Text>
              <Text style={styles.metricLabel}>{t('feedbackHelpful')}</Text>
            </View>
            {summary.average_rating != null ? (
              <View style={styles.metricBox}>
                <Text style={[styles.metricValue, { color: colors.copper }]}>{summary.average_rating.toFixed(1)}/5</Text>
                <Text style={styles.metricLabel}>★</Text>
              </View>
            ) : null}
          </View>
        </GlassCard>
      </FadeSlideIn>
    ) : null}
    {error ? <Text accessibilityRole="alert" style={styles.error}>{t(error)}</Text> : null}
    {!items.length ? (
      <FadeSlideIn delay={100} distance={12}>
        <GlassCard elevated={false} style={styles.emptyCard}>
          <Ionicons name="time-outline" size={28} color={colors.muted} />
          <Text style={styles.meta}>{t('historyEmpty')}</Text>
        </GlassCard>
      </FadeSlideIn>
    ) : items.map((entry, idx) => (
      <FadeSlideIn key={entry.id} delay={Math.min(idx * 50, 260)} distance={10}>
        <GlassCard style={styles.card}>
          <View style={styles.itemTop}>
            <AnimatedBadge label={entry.kind.toUpperCase()} tone="pale" />
            <Text style={styles.meta}>{new Date(entry.created_at).toLocaleString(lang)}</Text>
          </View>
          <Text style={styles.itemTitle}>{entry.summary}</Text>
          {session.state.status === 'authenticated' ? (
            <Pressable accessibilityRole="button" hitSlop={6} style={styles.action} onPress={() => void remove(entry.id)}>
              <Ionicons name="trash-outline" size={15} color={colors.danger} />
              <Text style={styles.error}>{t('clearEntry')}</Text>
            </Pressable>
          ) : null}
        </GlassCard>
      </FadeSlideIn>
    ))}
  </Screen>;
}

const useStyles = themed(colors => StyleSheet.create({
  statsCard: { backgroundColor: colors.pale, gap: 12 },
  statsHeader: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  metricsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  metricBox: { flex: 1, minWidth: 88, backgroundColor: colors.white, borderRadius: 14, padding: 12, alignItems: 'center', borderWidth: 1, borderColor: colors.line },
  metricValue: { fontFamily: editorial, fontSize: 24, color: colors.ink },
  metricLabel: { color: colors.muted, fontSize: 12, fontWeight: '700' },
  emptyCard: { alignItems: 'center', gap: 10, paddingVertical: 28 },
  card: { gap: 8 },
  itemTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 },
  cardTitle: { color: colors.ink, fontWeight: '800', fontSize: 16 },
  itemTitle: { color: colors.ink, fontWeight: '700', fontSize: 15, lineHeight: 22 },
  meta: { color: colors.muted, fontSize: 12 },
  error: { color: colors.danger, fontWeight: '700' },
  action: { flexDirection: 'row', alignItems: 'center', gap: 6, minHeight: 44, alignSelf: 'flex-start' },
}));
