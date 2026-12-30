import { useLocale } from './Locale';
import Ionicons from '@expo/vector-icons/Ionicons';
import { Link, useRouter } from 'expo-router';
import { useState } from 'react';
import { ImageBackground, Keyboard, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { categories, placeHref, quickLinks, searchParams, teaser } from '../services/discovery';
import type { PlaceSummary } from '../types/api';
import { editorial, useColors, themed } from './theme';

export function HomeHeader({ name }: { name?: string }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, lang } = useLocale();
  return <View style={styles.header}>
    <View style={styles.mark}><Ionicons name="compass-outline" color={colors.brandMarkIcon} size={23} /></View>
    <View style={styles.flex}>
      <Text style={styles.brand}>SMARTTOURISM MOROCCO</Text>
      <Text style={styles.greeting} numberOfLines={2}>{name?.trim() ? t('hello') + (lang === 'ar' ? '، ' : ', ') + name.trim() : t('greeting')}</Text>
    </View>
    <Link href="/profile" asChild>
      <Pressable accessibilityRole="link" accessibilityLabel={t('openProfile')} style={styles.profile}>
        <Ionicons name="person-outline" color={colors.green} size={23} />
      </Pressable>
    </Link>
  </View>;
}

export function HeroSection() {
  const styles = useStyles();
  const { t } = useLocale();
  return <ImageBackground source={require('../../assets/atlas-home.jpg')} resizeMode="cover"
    imageStyle={styles.heroImage} style={styles.hero}>
    <View style={styles.heroContent}>
      <Text accessibilityRole="header" style={styles.heroTitle}>{t('heroHeading')}</Text>
      <Text style={styles.heroCopy}>{t('heroCopy')}</Text>
    </View>
  </ImageBackground>;
}

export function SearchBar() {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  const [value, setValue] = useState('');
  const router = useRouter();
  const submit = () => {
    const params = searchParams(value);
    if (!params) return;
    Keyboard.dismiss();
    router.push({ pathname: '/explore', params: { q: '', category: '', city: '', ...params } });
  };
  const disabled = !value.trim();
  return <View style={styles.search}>
    <Ionicons name="search-outline" size={21} color={colors.green} />
    <TextInput accessibilityLabel={t('findCity')}
      placeholder={t('cityQuery')} placeholderTextColor={colors.muted} value={value}
      onChangeText={setValue} onSubmitEditing={submit} returnKeyType="search" maxLength={100}
      style={[styles.input, { textAlign: isRtl ? 'right' : 'left' }]} />
    <Pressable accessibilityRole="button" accessibilityLabel={t('startSearch')} onPress={submit}
      disabled={disabled} accessibilityState={{ disabled }} style={[styles.searchButton, disabled && styles.disabled]}>
      <Ionicons name={isRtl ? 'arrow-back' : 'arrow-forward'} size={20} color={colors.white} />
    </Pressable>
  </View>;
}

export function SectionTitle({ children }: { children: string }) {
  const styles = useStyles();
  return <Text accessibilityRole="header" style={styles.sectionTitle}>{children}</Text>;
}

export function CategoryCards() {
  const { t } = useLocale();
  const colors = useColors();
  const styles = useStyles();
  return <View style={styles.grid}>
    {categories.map(item => <Link key={item.value}
      href={{ pathname: '/explore', params: { q: '', city: '', category: item.value } }} asChild>
      <Pressable accessibilityRole="link"
        style={StyleSheet.flatten([styles.category, { backgroundColor: colors.isDark ? colors.pale : item.tint }])}>
        <Ionicons name={item.icon} color={colors.green} size={24} />
        <Text style={styles.cardLabel}>{t(item.label)}</Text>
      </Pressable>
    </Link>)}
  </View>;
}

export function QuickActions() {
  const { t } = useLocale();
  const colors = useColors();
  const styles = useStyles();
  return <View style={styles.grid}>
    {quickLinks.map(item => <Link key={item.path} href={item.path === '/explore' ?
      { pathname: '/explore', params: { q: '', city: '', category: '' } } : item.path} asChild>
      <Pressable accessibilityRole="link" style={styles.quick}>
        <Ionicons name={item.icon} color={colors.copper} size={21} />
        <Text style={styles.cardLabel}>{t(item.label)}</Text>
      </Pressable>
    </Link>)}
  </View>;
}

export function TouristPlaceCard({ place }: { place: PlaceSummary & { description: string } }) {
  const colors = useColors();
  const styles = useStyles();
  const { t, isRtl } = useLocale();
  return <Link href={placeHref(place.place_id)} asChild>
    <Pressable accessibilityRole="link" style={styles.place}>
      <View style={styles.flex}>
        <Text style={styles.brand}>{[t(place.category), place.city].filter(Boolean).join(' · ')}</Text>
        <Text style={styles.placeName}>{place.name}</Text>
        {place.description ? <Text style={styles.body} numberOfLines={3}>{teaser(place.description)}</Text> : null}
      </View>
      <Ionicons name={isRtl ? 'chevron-back' : 'chevron-forward'} size={19} color={colors.green} />
    </Pressable>
  </Link>;
}

const useStyles = themed(colors => StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  flex: { flex: 1, gap: 4 },
  mark: { height: 42, width: 42, borderRadius: 15, backgroundColor: colors.green, alignItems: 'center', justifyContent: 'center' },
  brand: { color: colors.copper, fontSize: 10, letterSpacing: 1.1, fontWeight: '800' },
  greeting: { color: colors.ink, fontSize: 21, fontFamily: editorial },
  profile: { height: 44, width: 44, borderRadius: 22, borderWidth: 1, borderColor: colors.line,
    backgroundColor: colors.white, alignItems: 'center', justifyContent: 'center' },
  hero: { backgroundColor: colors.green, minHeight: 245, justifyContent: 'center', overflow: 'hidden', borderRadius: 25 },
  heroImage: { opacity: .78 },
  heroContent: { backgroundColor: colors.heroScrim, alignSelf: 'flex-start', maxWidth: '74%', padding: 19, gap: 6, borderTopEndRadius: 18, borderBottomEndRadius: 18 },
  heroTitle: { color: colors.heroTitle, fontSize: 35, fontFamily: editorial, letterSpacing: -.8 },
  heroCopy: { color: colors.heroCopy, fontSize: 14, lineHeight: 21 },
  search: { minHeight: 58, flexDirection: 'row', alignItems: 'center', gap: 10, paddingHorizontal: 10,
    borderRadius: 17, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.white },
  input: { flex: 1, minHeight: 44, color: colors.ink, fontSize: 16 },
  searchButton: { width: 44, height: 44, backgroundColor: colors.green, borderRadius: 13,
    alignItems: 'center', justifyContent: 'center' },
  disabled: { opacity: .5 },
  sectionTitle: { color: colors.ink, fontSize: 26, fontFamily: editorial },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  category: { flexGrow: 1, flexBasis: '42%', minHeight: 75, borderRadius: 17, padding: 13, gap: 7 },
  quick: { flexGrow: 1, flexBasis: '42%', minHeight: 55, borderRadius: 15, padding: 12,
    flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  cardLabel: { color: colors.green, fontWeight: '700', flexShrink: 1 },
  place: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 15, borderRadius: 18,
    backgroundColor: colors.white, borderWidth: 1, borderColor: colors.line },
  placeName: { color: colors.ink, fontSize: 21, fontFamily: editorial },
  body: { color: colors.muted, fontSize: 14, lineHeight: 21 },
}));
