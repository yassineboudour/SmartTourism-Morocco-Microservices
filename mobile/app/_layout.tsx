import { LocaleProvider, useLocale } from "../src/ui/Locale";
import { Stack, type ErrorBoundaryProps } from 'expo-router';
import { StatusBar, View } from 'react-native';
import { useColors } from '../src/ui/theme';
import { SessionProvider, useSession } from '../src/services/SessionProvider';
import { Screen } from '../src/ui/Screen';
import { Feedback } from '../src/ui/Feedback';
import { sessionDestination } from '../src/services/authValidation';

export default function RootLayout() {
  return <LocaleProvider><SessionProvider><Navigation /></SessionProvider></LocaleProvider>;
}

export function ErrorBoundary({ retry }: ErrorBoundaryProps) {
  const { t } = useLocale();
  return <Screen><Feedback message={t('errorPage')} retry={() => void retry()} /></Screen>;
}

function Navigation() {
  const colors = useColors();
  const { state } = useSession();
  const { t, lang } = useLocale();
  if (state.status === 'loading') return <Screen><Feedback /></Screen>;
  const entered = sessionDestination(state.status) === '/(tabs)';
  return (
    <View style={{flex:1, direction:lang === 'ar' ? 'rtl' : 'ltr'}}>
      <StatusBar barStyle={colors.isDark ? 'light-content' : 'dark-content'} />
      <Stack screenOptions={{
        headerStyle: { backgroundColor: colors.canvas },
        headerTintColor: colors.green,
        headerShadowVisible: false,
        contentStyle: { backgroundColor: colors.canvas },
        animation: 'fade_from_bottom',
        animationDuration: 260,
      }}>
        <Stack.Protected guard={entered}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="places/[id]" options={{ title: t('place') }} />
          <Stack.Screen name="travel/index" options={{ title: t('travel') }} />
          <Stack.Screen name="travel/[kind]" options={{ title: t('official') }} />
          <Stack.Screen name="trip/index" options={{ title: t('trip') }} />
          <Stack.Screen name="profile" options={{ title: t('profile') }} />
          <Stack.Screen name="favorites" options={{ title: t('favorites') }} />
          <Stack.Screen name="history" options={{ title: t('history') }} />
        </Stack.Protected>
        <Stack.Protected guard={state.status !== 'authenticated'}>
          <Stack.Screen name="welcome" options={{ headerShown: false }} />
          <Stack.Screen name="login" options={{ title: t('login') }} />
          <Stack.Screen name="register" options={{ title: t('register') }} />
        </Stack.Protected>
      </Stack>
    </View>
  );
}
