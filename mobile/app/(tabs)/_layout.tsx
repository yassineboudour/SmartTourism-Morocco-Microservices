import { useLocale } from "../../src/ui/Locale";
import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';
import type { ComponentProps } from 'react';
import { useColors } from '../../src/ui/theme';

const tabs: { name: string; title: string; icon: ComponentProps<typeof Ionicons>['name'] }[] = [
  { name: 'index', title: 'Accueil', icon: 'home-outline' },
  { name: 'explore', title: 'Explorer', icon: 'compass-outline' },
  { name: 'map', title: 'Carte', icon: 'map-outline' },
  { name: 'recommendations', title: 'Suggestions', icon: 'sparkles-outline' },
  { name: 'assistant', title: 'Assistant', icon: 'chatbubble-ellipses-outline' },
];

export default function TabsLayout() {
  const colors = useColors();
  const { t } = useLocale();
  return (
    <Tabs screenOptions={{ headerShown: false, tabBarActiveTintColor: colors.green,
      tabBarInactiveTintColor: colors.muted, tabBarStyle: { backgroundColor: colors.white, borderTopColor: colors.line },
      tabBarLabelStyle: { fontSize: 12, fontWeight: '600' } }}>
      {tabs.map(tab => (
        <Tabs.Screen key={tab.name} name={tab.name} options={{ title: t(tab.name),
          tabBarIcon: ({ focused, size }) => <Ionicons name={focused ? tab.icon.replace('-outline', '') as typeof tab.icon : tab.icon}
            color={focused ? colors.green : colors.muted} size={size} /> }} />
      ))}
    </Tabs>
  );
}
