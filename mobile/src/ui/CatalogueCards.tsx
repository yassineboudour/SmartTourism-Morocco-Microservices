import { useLocale } from './Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link } from 'expo-router';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { placeHref } from '../services/discovery';
import type { PlaceSummary } from '../types/api';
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
    {!!text && <Pressable accessibilityRole="button" accessibilityLabel={t('clearSearch')}
      style={styles.clear} onPress={() => change('')}><Ionicons name="close-circle-outline" size={23}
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
    <Text accessibilityRole="header" style={styles.label}>{title}</Text>
    <ScrollView horizontal keyboardShouldPersistTaps="handled" showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.options}>
      {['', ...options].map(value => <Pressable key={value} accessibilityRole="button"
        accessibilityState={{ selected: value === selected }}
        style={[styles.chip, value === selected && styles.selected]} onPress={() => select(value)}>
        <Text style={value === selected ? styles.selectedText : styles.label}>{value ? t(value) : t('all')}</Text>
      </Pressable>)}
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
        <Text style={styles.name}>{place.name}</Text>
        <Text style={styles.meta}>{[t(place.category), place.city ?? place.region].filter(Boolean).join(' · ')}</Text>
        {place.description_excerpt ? <Text numberOfLines={2} style={styles.meta}>{place.description_excerpt}</Text> : null}
      </View>
      <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} color={colors.muted} size={18} />
    </Pressable>
  </Link>;
}

const useStyles = themed(colors => StyleSheet.create({
  search: { flexDirection: 'row', gap: 10, alignItems: 'center', paddingHorizontal: 12,
    backgroundColor: colors.white, borderColor: colors.line, borderWidth: 1, borderRadius: 16 },
  input: { flex: 1, minHeight: 52, color: colors.ink, fontSize: 16 },
  clear: { minHeight: 44, minWidth: 44, alignItems: 'center', justifyContent: 'center' },
  row: { gap: 6 },
  options: { gap: 8 },
  label: { fontWeight: '700', color: colors.green },
  chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: 14, borderRadius: 17,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  selected: { backgroundColor: colors.green, borderColor: colors.green },
  selectedText: { color: colors.white, fontWeight: '700' },
  card: { flexDirection: 'row', alignItems: 'center', gap: 11, padding: 14, borderRadius: 18,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  content: { flex: 1, gap: 4 },
  icon: { height: 42, width: 42, borderRadius: 13, backgroundColor: colors.pale,
    alignItems: 'center', justifyContent: 'center' },
  name: { color: colors.ink, fontFamily: editorial, fontSize: 19 },
  meta: { color: colors.muted, fontSize: 13, lineHeight: 19 },
}));
