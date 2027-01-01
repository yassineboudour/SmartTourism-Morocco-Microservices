import { useLocale } from "../../src/ui/Locale";
import Ionicons from '@expo/vector-icons/Ionicons';
import { Tabs } from 'expo-router';
import type { ComponentProps } from 'react';
import { View } from 'react-native';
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
    <Tabs screenOptions={{
      headerShown: false,
      animation: 'shift',
      tabBarActiveTintColor: colors.green,
      tabBarInactiveTintColor: colors.muted,
      tabBarStyle: {
        backgroundColor: colors.white,
        borderTopColor: colors.line,
        borderTopWidth: 0.5,
        minHeight: 64,
        paddingTop: 6,
        paddingBottom: 8,
        elevation: 8,
        shadowColor: '#000',
        shadowOpacity: 0.08,
        shadowRadius: 12,
        shadowOffset: { width: 0, height: -4 },
      },
      tabBarLabelStyle: { fontSize: 11, fontWeight: '700', marginTop: 2 },
    }}>
      {tabs.map(tab => (
        <Tabs.Screen key={tab.name} name={tab.name} options={{
          title: t(tab.name),
          tabBarIcon: ({ focused, size }) => (
            <View style={{
              paddingHorizontal: 14,
              paddingVertical: 4,
              borderRadius: 14,
              backgroundColor: focused ? colors.pale : 'transparent',
            }}>
              <Ionicons
                name={focused ? tab.icon.replace('-outline', '') as typeof tab.icon : tab.icon}
                color={focused ? colors.green : colors.muted}
                size={focused ? size : size - 1}
              />
            </View>
          ),
        }} />
      ))}
    </Tabs>
  );
}
