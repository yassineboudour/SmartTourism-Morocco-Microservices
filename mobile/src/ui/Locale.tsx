import AsyncStorage from '@react-native-async-storage/async-storage';
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { Pressable, Text, View } from 'react-native';
import { isRtl, translate, type Language } from '../services/language';
import { ThemeContext, type ThemeMode, useColors } from './theme';

const Locale = createContext<{ mode: ThemeMode; setMode: (mode: ThemeMode) => void;  lang: Language; choose: (lang: Language) => void }>({mode:'system', setMode: () => {}, lang:'fr', choose: () => {}});
export function LocaleProvider({children}: {children: ReactNode}) {
  const [lang, setLang] = useState<Language>('fr');
  const [mode, setMode] = useState<ThemeMode>('system');
  const chosenMode = useRef(false);
  const changed = useRef(false);
  useEffect(() => {
    let active = true;
    AsyncStorage.getItem('ui.theme').then(value => {
      if (active && !chosenMode.current && (value === 'light' || value === 'dark')) setMode(value);
    }).catch(() => {});
    AsyncStorage.getItem('ui.language').then(value => {
      if (active && !changed.current && (value === 'en' || value === 'ar')) setLang(value);
    }).catch(() => {});
    return () => { active = false; };
  }, []);
  function choose(value: Language) {
    changed.current = true;
    setLang(value);
    void AsyncStorage.setItem('ui.language', value).catch(() => {});
  }
  function changeMode(value: ThemeMode) {
    chosenMode.current = true;
    setMode(value);
    void AsyncStorage.setItem('ui.theme', value).catch(() => {});
  }
  return <ThemeContext.Provider value={mode}>
    <Locale.Provider value={{lang, choose, mode, setMode:changeMode}}>{children}</Locale.Provider>
  </ThemeContext.Provider>;
}
export function useLocale() {
  const {lang, choose} = useContext(Locale);
  return {lang, choose, isRtl: isRtl(lang), t: (key: string, n?: number) => translate(lang, key, n)};
}
export function LanguageMenu() {
  const colors = useColors();
  const {mode, setMode} = useContext(Locale);
  const {lang, choose, isRtl: rtl, t} = useLocale();
  return <View style={{gap:8, direction: rtl ? 'rtl' : 'ltr'}}>
    <Text style={{color:colors.ink}}>{t('language')}</Text>
    <View style={{flexDirection:'row', flexWrap:'wrap', gap:16}}>
      {(['fr','en','ar'] as const).map(code => <Pressable key={code} accessibilityRole="radio"
        accessibilityState={{checked:lang === code}} onPress={() => choose(code)}
        style={{minHeight:44, justifyContent:'center'}}>
        <Text style={{color:colors.green, fontWeight:lang === code ? '900':'400'}}>
          {{fr:'Français',en:'English',ar:'العربية'}[code]}</Text>
      </Pressable>)}
    </View>
    <Text style={{color:colors.ink}}>{t('appearance')}</Text>
    <View style={{flexDirection:'row', flexWrap:'wrap', gap:16}}>
      {(['system','light','dark'] as const).map(key => <Pressable key={key} accessibilityRole="radio"
        accessibilityState={{checked:mode === key}} onPress={() => setMode(key)}
        style={{minHeight:48, justifyContent:'center'}}>
        <Text style={{color:colors.green, fontWeight:mode === key ? '900':'400'}}>{t(key)}</Text>
      </Pressable>)}
    </View>
  </View>;
}
