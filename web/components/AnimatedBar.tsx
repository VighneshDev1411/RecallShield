import { useEffect } from "react";
import { StyleSheet, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useSharedValue, withDelay, withTiming } from "react-native-reanimated";
import { radius, space, useTheme } from "@/lib/theme";
import { clampFraction } from "@/lib/trace";
import { Text } from "./Text";

export function AnimatedFill({ fraction, delay = 0, color, height = 8 }: { fraction: number; delay?: number; color: string; height?: number }) {
  const { colors } = useTheme();
  const width = useSharedValue(0);
  useEffect(() => {
    width.set(withDelay(delay, withTiming(clampFraction(fraction), { duration: 750, easing: Easing.out(Easing.cubic) })));
  }, [width, fraction, delay]);
  const style = useAnimatedStyle(() => ({ width: `${width.get() * 100}%` }));
  return (
    <View style={[styles.track, { height, backgroundColor: colors.surfaceAlt }]}>
      <Animated.View style={[styles.fill, { backgroundColor: color }, style]} />
    </View>
  );
}

export function BarRow({
  label,
  value,
  fraction,
  display,
  highlight = false,
  delay = 0,
  muted = false,
}: {
  label: string;
  value?: number;
  fraction: number;
  display: string;
  highlight?: boolean;
  delay?: number;
  muted?: boolean;
}) {
  const { colors } = useTheme();
  return (
    <View style={styles.row} accessibilityLabel={`${label}: ${display}`} accessible>
      <Text variant="caption" weight={highlight ? "800" : "600"} style={styles.label} numberOfLines={1}>
        {label}
      </Text>
      <AnimatedFill fraction={fraction} delay={delay} color={highlight ? colors.accent : muted ? colors.inkMuted : colors.ink} height={10} />
      <Text variant="caption" weight={highlight ? "800" : "500"} style={styles.value}>
        {value !== undefined && Number.isNaN(value) ? "—" : display}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  track: { flex: 1, borderRadius: radius.pill, overflow: "hidden" },
  fill: { height: "100%", borderRadius: radius.pill },
  row: { flexDirection: "row", alignItems: "center", gap: space.md },
  label: { width: 104 },
  value: { width: 52, textAlign: "right", fontFamily: "Menlo" },
});
