import { useState } from 'react';
import { Keyboard, Pressable, Text, TextInput, View } from 'react-native';
import { pageOf } from '../services/options';
import { useLocale } from './Locale';
import { useColors } from './theme';

export function Picker({options, value, select, aliases, clearable = false}: {
  aliases?: Record<string, string[]>;
  options: readonly string[]; value: string; select: (value: string) => void; clearable?: boolean;
}) {
  const colors = useColors();
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const {t, isRtl} = useLocale();
  const {items, remaining} = pageOf(options, query, page, !clearable || !!aliases, aliases);
  function choose(item: string) {
    Keyboard.dismiss();
    select(item);
    setQuery('');
    setPage(0);
  }
  function button(label: string, action: () => void, selected = false, key = "button:" + label) {
    return <Pressable key={key} accessibilityRole="button" accessibilityState={{selected}}
      onPress={action} style={{maxWidth:'100%', minHeight:48, justifyContent:'center', paddingHorizontal:12,
        borderRadius:16, borderWidth:1, borderColor:colors.line, backgroundColor:selected ? colors.green : colors.white}}>
      <Text style={{color:selected ? colors.white : colors.green}}>{label}</Text>
    </Pressable>;
  }
  return <View style={{gap:8, direction: isRtl ? 'rtl' : 'ltr'}}>
    <TextInput accessibilityLabel={t('search')} placeholder={t('search')} value={query}
      placeholderTextColor={colors.muted} onChangeText={text => {setPage(0); setQuery(text);}}
      returnKeyType="search" onSubmitEditing={() => {if (items.length === 1 && !remaining) choose(items[0]!);}}
      style={{color:colors.ink, backgroundColor:colors.white, borderWidth:1, borderColor:colors.line, minHeight:46, padding:12, borderRadius:12, textAlign: isRtl ? 'right' : 'left'}} />
    <Text accessibilityLiveRegion="polite" style={{color:colors.muted}}>{t('selected')} · {value || t('all')}</Text>
    <View style={{flexDirection:'row', flexWrap:'wrap', gap:8}}>
      {clearable && button(t('all'), () => choose(''), !value)}
      {items.map(item => button(item, () => choose(item), value === item, 'item:' + item))}
      {!items.length && <Text style={{color:colors.muted}}>{t('empty')}</Text>}
      {page > 0 && button(t('back'), () => setPage(page - 1))}
      {remaining > 0 && button(t('more', remaining), () => setPage(page + 1))}
    </View>
  </View>;
}
