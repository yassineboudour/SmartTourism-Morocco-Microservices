import { useLocale } from './Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { placeHref } from '../services/discovery';
import type { PlaceSummary } from '../types/api';
import { ScalePressable } from './Motion';
import { editorial, useColors, themed } from './theme';

export function ExplorerSearch({ text, change, submit }: {
  text: string; change: (value: string) => void; submit: () => void;
}) {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  return <View style={styles.search}>
    <Ionicons name="search-outline" size={21} color={colors.green} />
    <TextInput accessibilityLabel={t('findCity')} value={text} onChangeText={change}
      onSubmitEditing={submit} returnKeyType="search" maxLength={100}
      style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]}
      placeholder={t('cityQuery')} placeholderTextColor={colors.muted} />
    {!!text && <Pressable accessibilityRole="button" accessibilityLabel={t('clearSearch')} hitSlop={8}
      style={styles.clear} onPress={() => change('')}><Ionicons name="close-circle-outline" size={22}
        color={colors.green} /></Pressable>}
  </View>;
}

export function FilterRow({ title, values, selected, select }: {
  title: string; values: string[]; selected: string; select: (value: string) => void;
}) {
  const styles = useStyles();
  const { t } = useLocale();
  const options = selected && !values.includes(selected) ? [selected, ...values] : values;
  return <View style={styles.row}>
    <Text accessibilityRole="header" style={styles.rowTitle}>{title}</Text>
    <ScrollView horizontal keyboardShouldPersistTaps="handled" showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.options}>
      {['', ...options].map(value => (
        <ScalePressable key={value} activeScale={0.96} accessibilityRole="button"
          accessibilityState={{ selected: value === selected }}
          style={[styles.chip, value === selected && styles.selected]} onPress={() => select(value)}>
          <Text style={value === selected ? styles.selectedText : styles.label}>{value ? t(value) : t('all')}</Text>
        </ScalePressable>
      ))}
    </ScrollView>
  </View>;
}

export function PlaceCard({ place }: { place: PlaceSummary }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  return <Link href={placeHref(place.place_id)} asChild>
    <Pressable accessibilityRole="link" style={styles.card}>
      <View style={styles.icon}><Ionicons name="location-outline" color={colors.green} size={22} /></View>
      <View style={styles.content}>
        <Text style={styles.categoryTag}>{[t(place.category), place.city ?? place.region].filter(Boolean).join(' · ')}</Text>
        <Text style={styles.name}>{place.name}</Text>
        {place.description_excerpt ? <Text numberOfLines={2} style={styles.meta}>{place.description_excerpt}</Text> : null}
      </View>
      <View style={styles.chevronWrap}>
        <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} color={colors.green} size={16} />
      </View>
    </Pressable>
  </Link>;
}

const useStyles = themed(colors => StyleSheet.create({
  search: { flexDirection: 'row', gap: 10, alignItems: 'center', paddingHorizontal: 14,
    backgroundColor: colors.white, borderColor: colors.line, borderWidth: 1, borderRadius: 18,
    elevation: 2, shadowColor: '#000', shadowOpacity: 0.05, shadowRadius: 8, shadowOffset: { width: 0, height: 2 } },
  input: { flex: 1, minHeight: 52, color: colors.ink, fontSize: 16 },
  clear: { minHeight: 44, minWidth: 44, alignItems: 'center', justifyContent: 'center' },
  row: { gap: 8 },
  rowTitle: { fontWeight: '800', color: colors.ink, fontSize: 13, letterSpacing: 0.3 },
  options: { gap: 8, paddingVertical: 2 },
  label: { fontWeight: '700', color: colors.green, fontSize: 13 },
  chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 14, borderRadius: 18,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  selected: { backgroundColor: colors.green, borderColor: colors.green },
  selectedText: { color: colors.white, fontWeight: '700', fontSize: 13 },
  card: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 14, borderRadius: 20,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line,
    elevation: 2, shadowColor: '#000', shadowOpacity: 0.06, shadowRadius: 10, shadowOffset: { width: 0, height: 3 } },
  content: { flex: 1, gap: 3 },
  icon: { height: 44, width: 44, borderRadius: 14, backgroundColor: colors.pale,
    alignItems: 'center', justifyContent: 'center' },
  categoryTag: { color: colors.copper, fontSize: 10, fontWeight: '800', letterSpacing: 0.8 },
  name: { color: colors.ink, fontFamily: editorial, fontSize: 19 },
  meta: { color: colors.muted, fontSize: 13, lineHeight: 19 },
  chevronWrap: { width: 32, height: 32, borderRadius: 16, backgroundColor: colors.pale, alignItems: 'center', justifyContent: 'center' },
}));
