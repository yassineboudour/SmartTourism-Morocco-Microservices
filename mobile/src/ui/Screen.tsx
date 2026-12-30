import { useLocale } from "./Locale";
import type { ReactNode } from 'react';
import { RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { editorial, useColors, themed } from './theme';

export function Screen({ children, top = true, refresh }: {
  children: ReactNode; top?: boolean; refresh?: { active: boolean; run: () => void };
}) {
  const colors = useColors();
  const styles = useStyles();
  const { lang } = useLocale();
  return (
    <SafeAreaView style={[styles.root, { direction: lang === "ar" ? "rtl" : "ltr" }]} edges={top ? ['top', 'left', 'right'] : ['bottom', 'left', 'right']}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled"
        refreshControl={refresh ? <RefreshControl refreshing={refresh.active} onRefresh={refresh.run}
          tintColor={colors.green} colors={[colors.green]} /> : undefined}>{children}</ScrollView>
    </SafeAreaView>
  );
}

export function Heading({ eyebrow, title, subtitle }: { eyebrow: string; title: string; subtitle?: string }) {
  const styles = useStyles();
  return (
    <View style={styles.heading}>
      <Text style={styles.eyebrow}>{eyebrow}</Text>
      <Text accessibilityRole="header" style={styles.title}>{title}</Text>
      {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
    </View>
  );
}

const useStyles = themed(colors => StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.canvas },
  content: { padding: 20, paddingBottom: 28, gap: 18, width: '100%', maxWidth: 640, alignSelf: 'center' },
  heading: { gap: 9, marginTop: 6 },
  eyebrow: { color: colors.copper, fontSize: 11, fontWeight: '800', letterSpacing: 2.2 },
  title: { fontFamily: editorial, fontSize: 37, color: colors.ink, letterSpacing: -1.2 },
  subtitle: { color: colors.muted, fontSize: 15, lineHeight: 23 },
}));
