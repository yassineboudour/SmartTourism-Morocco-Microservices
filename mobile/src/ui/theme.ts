import { createContext, useContext } from 'react';
import { Platform, useColorScheme } from 'react-native';
import { dark, light, type Palette } from './palette';

export { dark, light, type Palette };

export type ThemeMode = 'system' | 'light' | 'dark';
export const ThemeContext = createContext<ThemeMode>('system');

export function useColors(): Palette {
  const mode = useContext(ThemeContext);
  const system = useColorScheme();
  return (mode === 'system' ? system : mode) === 'dark' ? dark : light;
}

// Construct each stylesheet once and keep form and navigation state during switches.
export function themed<T>(create: (colors: Palette) => T) {
  const lightStyles = create(light);
  const darkStyles = create(dark);
  return function useStyles() {
    return useColors() === dark ? darkStyles : lightStyles;
  };
}

export const editorial = Platform.select({ ios: 'Georgia', android: 'serif', default: 'serif' });
