import { Picker } from '../../src/ui/Picker';
import { useLocale } from '../../src/ui/Locale';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { FlatList, Keyboard, Pressable, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { api } from '../../src/services/api';
import { catalogueQuery, SEARCH_DELAY } from '../../src/services/catalogue';
import { useCatalogue } from '../../src/services/useCatalogue';
import { useRequest } from '../../src/services/useRequest';
import { ExplorerSearch, FilterRow, PlaceCard } from '../../src/ui/CatalogueCards';
import { Feedback } from '../../src/ui/Feedback';
import { ScalePressable } from '../../src/ui/Motion';
import { Heading } from '../../src/ui/Screen';
import { themed } from '../../src/ui/theme';

export default function Explore() {
  const params = useLocalSearchParams<{ q?: string; category?: string; city?: string }>();
  const value = (input: unknown) => typeof input === 'string' ? input.slice(0, 100) : '';
  const initial = { q: value(params.q), category: value(params.category), city: value(params.city) };
  return <Catalogue key={JSON.stringify(initial)} initial={initial} />;
}

function Catalogue({ initial }: { initial: { q: string; category: string; city: string } }) {
  const styles = useStyles();
  const { t, lang, isRtl } = useLocale();
  const [text, setText] = useState(initial.q);
  const [query, setQuery] = useState(initial.q);
  const [category, setCategory] = useState(initial.category);
  const [city, setCity] = useState(initial.city);
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text), SEARCH_DELAY);
    return () => clearTimeout(timer);
  }, [text]);
  const filters = useRequest(api.catalogueFilters);
  const effective = catalogueQuery(query, category, city);
  const list = useCatalogue(effective);
  const options = filters.state.status === 'loaded' ? filters.state.data : { cities: [], categories: [] };
  const reset = () => { setText(''); setQuery(''); setCategory(''); setCity(''); };
  const refresh = () => {
    if (filters.state.status === 'error') filters.retry();
    list.refresh();
  };
  const head = <View style={styles.header}>
    <Heading eyebrow={t('catalogue')} title={t('browse')} />
    <ExplorerSearch text={text} change={value => { setText(value); if (!value) setQuery(''); }}
      submit={() => { Keyboard.dismiss(); setQuery(text); }} />
    {options.categories.length || category ? <FilterRow title={t('category')} values={options.categories}
      selected={category} select={setCategory} /> : null}
    {options.cities.length || effective.city ? <Picker aliases={options.city_aliases} options={options.cities} clearable
      value={effective.city} select={value => { setCity(value); if (!city && effective.city && text) {
        setText(''); setQuery('');
      } }} /> : null}
    {filters.state.status === 'error' ? <Feedback message={t('filtersDown')} retry={filters.retry} /> : null}
    {text || category || city ? <Pressable accessibilityRole="button" hitSlop={6} style={styles.action} onPress={reset}>
      <Text style={styles.label}>{t('reset')}</Text>
    </Pressable> : null}
    {list.busy !== 'initial' && !list.error ? <View style={styles.countPill}><Text accessibilityLiveRegion="polite" style={styles.countText}>
      {list.total.toLocaleString(lang)} {t('units')} · {list.items.length.toLocaleString(lang)} {t('visited')}
    </Text></View> : null}
  </View>;

  return <SafeAreaView style={[styles.root, { direction: isRtl ? 'rtl' : 'ltr' }]} edges={['top', 'left', 'right']}>
    <FlatList data={list.items} keyExtractor={item => String(item.place_id)} renderItem={({ item }) => <PlaceCard place={item} />}
      ItemSeparatorComponent={() => <View style={styles.gap} />} contentContainerStyle={styles.list}
      keyboardShouldPersistTaps="handled" ListHeaderComponent={head} refreshing={list.busy === 'refresh'} onRefresh={refresh}
      ListEmptyComponent={list.busy ? <Feedback /> : list.error ? undefined :
        <Feedback message={t('noMatch')} />}
      ListFooterComponent={<View style={styles.footer}>
        {list.error ? <Feedback message={t('resultsDown')}
          retry={list.error === 'more' ? list.more : refresh} /> : null}
        {list.busy === 'more' ? <Feedback /> : null}
        {list.hasMore && !list.busy && !list.error ?
          <ScalePressable accessibilityRole="button" style={styles.more} onPress={list.more}>
            <Text style={styles.label}>{t('loadMore')}</Text>
          </ScalePressable> : null}
      </View>} />
  </SafeAreaView>;
}

const useStyles = themed(colors => StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.canvas },
  list: { padding: 20, width: '100%', maxWidth: 640, alignSelf: 'center' },
  header: { gap: 14, marginBottom: 14 },
  footer: { paddingTop: 16, paddingBottom: 14 },
  gap: { height: 10 },
  action: { minHeight: 44, alignSelf: 'flex-start', justifyContent: 'center', paddingHorizontal: 12, borderRadius: 12, backgroundColor: colors.pale },
  countPill: { alignSelf: 'flex-start', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 12, backgroundColor: colors.pale },
  countText: { color: colors.green, fontWeight: '700', fontSize: 12 },
  more: { minHeight: 50, borderRadius: 16, backgroundColor: colors.pale, borderWidth: 1, borderColor: colors.line, alignItems: 'center', justifyContent: 'center' },
  label: { color: colors.green, fontWeight: '800' },
}));
