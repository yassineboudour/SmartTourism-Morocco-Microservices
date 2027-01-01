import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Pressable,
  StyleSheet,
  Text,
  View,
  type AccessibilityRole,
  type AccessibilityState,
  type DimensionValue,
  type Insets,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { useColors } from './theme';

let cachedReducedMotion = false;

export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(cachedReducedMotion);

  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then(enabled => {
        cachedReducedMotion = Boolean(enabled);
        if (active) setReduced(Boolean(enabled));
      })
      .catch(() => undefined);

    const subscription = AccessibilityInfo.addEventListener(
      'reduceMotionChanged',
      enabled => {
        cachedReducedMotion = Boolean(enabled);
        if (active) setReduced(Boolean(enabled));
      },
    );

    return () => {
      active = false;
      subscription?.remove?.();
    };
  }, []);

  return reduced;
}

export function FadeSlideIn({
  children,
  delay = 0,
  distance = 14,
  duration = 320,
  style,
}: {
  children: ReactNode;
  delay?: number;
  distance?: number;
  duration?: number;
  style?: StyleProp<ViewStyle>;
}) {
  const reducedMotion = useReducedMotion();
  const opacity = useRef(new Animated.Value(reducedMotion ? 1 : 0)).current;
  const translateY = useRef(new Animated.Value(reducedMotion ? 0 : distance)).current;

  useEffect(() => {
    if (reducedMotion) {
      opacity.setValue(1);
      translateY.setValue(0);
      return;
    }
    opacity.setValue(0);
    translateY.setValue(distance);
    const anim = Animated.parallel([
      Animated.timing(opacity, {
        toValue: 1,
        duration,
        delay,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(translateY, {
        toValue: 0,
        duration,
        delay,
        easing: Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
    ]);
    anim.start();
    return () => anim.stop();
  }, [delay, distance, duration, opacity, reducedMotion, translateY]);

  return (
    <Animated.View style={[style, { opacity, transform: [{ translateY }] }]}>
      {children}
    </Animated.View>
  );
}

export function StaggerGroup({
  children,
  step = 75,
  initialDelay = 0,
  style,
}: {
  children: ReactNode[];
  step?: number;
  initialDelay?: number;
  style?: StyleProp<ViewStyle>;
}) {
  return (
    <View style={style}>
      {children.map((child, idx) => (
        <FadeSlideIn key={idx} delay={Math.min(initialDelay + idx * step, 420)} distance={12}>
          {child}
        </FadeSlideIn>
      ))}
    </View>
  );
}

export function ScalePressable({
  children,
  onPress,
  disabled,
  style,
  accessibilityRole,
  accessibilityLabel,
  accessibilityState,
  hitSlop,
  activeScale = 0.97,
}: {
  children: ReactNode;
  onPress?: () => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  accessibilityRole?: AccessibilityRole;
  accessibilityLabel?: string;
  accessibilityState?: AccessibilityState;
  hitSlop?: Insets | number;
  activeScale?: number;
}) {
  const reducedMotion = useReducedMotion();
  const scale = useRef(new Animated.Value(1)).current;
  const opacity = useRef(new Animated.Value(1)).current;

  const animatePress = (pressed: boolean) => {
    if (reducedMotion) {
      opacity.setValue(pressed ? 0.78 : 1);
      scale.setValue(1);
      return;
    }
    Animated.parallel([
      Animated.timing(scale, {
        toValue: pressed ? activeScale : 1,
        duration: pressed ? 90 : 140,
        easing: pressed ? Easing.out(Easing.quad) : Easing.out(Easing.cubic),
        useNativeDriver: true,
      }),
      Animated.timing(opacity, {
        toValue: pressed ? 0.92 : 1,
        duration: pressed ? 90 : 130,
        easing: Easing.out(Easing.quad),
        useNativeDriver: true,
      }),
    ]).start();
  };

  return (
    <Animated.View style={{ transform: [{ scale }], opacity }}>
      <Pressable
        onPress={onPress}
        disabled={disabled}
        hitSlop={hitSlop}
        accessibilityRole={accessibilityRole}
        accessibilityLabel={accessibilityLabel}
        accessibilityState={accessibilityState}
        onPressIn={() => { if (!disabled) animatePress(true); }}
        onPressOut={() => animatePress(false)}
        style={style}
      >
        {children}
      </Pressable>
    </Animated.View>
  );
}

/**
 * Antigravity floating translucent surface card honoring semantic palette tokens.
 * Uses subtle layered depth, soft diffused shadow, and crisp 1px border.
 */
export function GlassCard({
  children,
  style,
  elevated = true,
}: {
  children: ReactNode;
  style?: StyleProp<ViewStyle>;
  elevated?: boolean;
}) {
  const colors = useColors();
  return (
    <View
      style={[
        motionStyles.glassBase,
        {
          backgroundColor: colors.white,
          borderColor: colors.line,
        },
        elevated ? motionStyles.glassElevated : motionStyles.glassSubtle,
        style,
      ]}
    >
      {children}
    </View>
  );
}

export function AnimatedBadge({
  label,
  tone = 'pale',
}: {
  label: string;
  tone?: 'pale' | 'copper' | 'green' | 'warning';
}) {
  const colors = useColors();
  const bg = tone === 'green'
    ? colors.green
    : tone === 'copper'
      ? colors.copper
      : tone === 'warning'
        ? colors.warningBg
        : colors.pale;
  const fg = tone === 'green' || tone === 'copper'
    ? colors.white
    : tone === 'warning'
      ? colors.copper
      : colors.green;

  return (
    <View style={[motionStyles.badge, { backgroundColor: bg }]}>
      <Text style={[motionStyles.badgeText, { color: fg }]} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

export function ShimmerBox({
  width = '100%',
  height = 16,
  radius = 10,
  style,
}: {
  width?: DimensionValue;
  height?: number;
  radius?: number;
  style?: StyleProp<ViewStyle>;
}) {
  const colors = useColors();
  const reducedMotion = useReducedMotion();
  const pulse = useRef(new Animated.Value(reducedMotion ? 0.65 : 0.35)).current;

  useEffect(() => {
    if (reducedMotion) {
      pulse.setValue(0.65);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, {
          toValue: 0.85,
          duration: 750,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
        Animated.timing(pulse, {
          toValue: 0.35,
          duration: 750,
          easing: Easing.inOut(Easing.ease),
          useNativeDriver: true,
        }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse, reducedMotion]);

  return (
    <Animated.View
      style={[
        {
          width,
          height,
          borderRadius: radius,
          backgroundColor: colors.pale,
          opacity: pulse,
        },
        style,
      ]}
    />
  );
}

export function ShimmerList({ count = 2 }: { count?: number }) {
  return (
    <View style={motionStyles.shimmerWrap}>
      {Array.from({ length: count }).map((_, index) => (
        <View key={index} style={motionStyles.shimmerRow}>
          <ShimmerBox width="36%" height={12} radius={6} />
          <ShimmerBox width="78%" height={18} radius={8} />
          <ShimmerBox width="92%" height={13} radius={6} />
        </View>
      ))}
    </View>
  );
}

export function TypingDots() {
  const colors = useColors();
  const reducedMotion = useReducedMotion();
  const dots = [
    useRef(new Animated.Value(reducedMotion ? 0.8 : 0.25)).current,
    useRef(new Animated.Value(reducedMotion ? 0.8 : 0.25)).current,
    useRef(new Animated.Value(reducedMotion ? 0.8 : 0.25)).current,
  ];

  useEffect(() => {
    if (reducedMotion) {
      dots.forEach(dot => dot.setValue(0.8));
      return;
    }
    const animations = dots.map((dot, idx) =>
      Animated.loop(
        Animated.sequence([
          Animated.delay(idx * 180),
          Animated.timing(dot, {
            toValue: 1,
            duration: 400,
            easing: Easing.inOut(Easing.ease),
            useNativeDriver: true,
          }),
          Animated.timing(dot, {
            toValue: 0.25,
            duration: 400,
            easing: Easing.inOut(Easing.ease),
            useNativeDriver: true,
          }),
        ]),
      ),
    );
    animations.forEach(a => a.start());
    return () => animations.forEach(a => a.stop());
  }, [reducedMotion]);

  return (
    <View style={motionStyles.dotsRow}>
      {dots.map((opacity, idx) => (
        <Animated.View
          key={idx}
          style={[
            motionStyles.dot,
            { backgroundColor: colors.green, opacity },
          ]}
        />
      ))}
    </View>
  );
}

export function PulseDot({ color, size = 10 }: { color: string; size?: number }) {
  const reducedMotion = useReducedMotion();
  const scale = useRef(new Animated.Value(1)).current;
  const opacity = useRef(new Animated.Value(reducedMotion ? 0.55 : 0.9)).current;

  useEffect(() => {
    if (reducedMotion) {
      scale.setValue(1);
      opacity.setValue(0.55);
      return;
    }
    const loop = Animated.loop(
      Animated.sequence([
        Animated.parallel([
          Animated.timing(scale, { toValue: 1.45, duration: 900, useNativeDriver: true }),
          Animated.timing(opacity, { toValue: 0.35, duration: 900, useNativeDriver: true }),
        ]),
        Animated.parallel([
          Animated.timing(scale, { toValue: 1, duration: 900, useNativeDriver: true }),
          Animated.timing(opacity, { toValue: 0.9, duration: 900, useNativeDriver: true }),
        ]),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [opacity, reducedMotion, scale]);

  return (
    <View style={{ width: size * 1.6, height: size * 1.6, alignItems: 'center', justifyContent: 'center' }}>
      <Animated.View
        style={{
          position: 'absolute',
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: color,
          opacity,
          transform: [{ scale }],
        }}
      />
      <View
        style={{
          width: size * 0.65,
          height: size * 0.65,
          borderRadius: size / 2,
          backgroundColor: color,
        }}
      />
    </View>
  );
}

const motionStyles = StyleSheet.create({
  glassBase: {
    borderRadius: 20,
    borderWidth: 1,
    padding: 16,
  },
  glassElevated: {
    shadowColor: '#000',
    shadowOpacity: 0.08,
    shadowRadius: 16,
    shadowOffset: { width: 0, height: 6 },
    elevation: 4,
  },
  glassSubtle: {
    shadowColor: '#000',
    shadowOpacity: 0.04,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 2 },
    elevation: 2,
  },
  badge: {
    alignSelf: 'flex-start',
    borderRadius: 10,
    paddingHorizontal: 9,
    paddingVertical: 4,
  },
  badgeText: {
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.3,
  },
  shimmerWrap: { width: '100%', gap: 12 },
  shimmerRow: { gap: 8 },
  dotsRow: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingVertical: 8, paddingHorizontal: 4 },
  dot: { width: 8, height: 8, borderRadius: 4 },
});
