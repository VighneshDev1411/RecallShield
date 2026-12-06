import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import Animated, {
  Easing,
  FadeIn,
  FadeInDown,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withTiming,
} from "react-native-reanimated";
import { channelLabel, channelIcon } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import { traceStages } from "@/lib/trace";
import type { SearchResponse } from "@/lib/types";
import { AnimatedFill } from "./AnimatedBar";
import { Icon, type IconName } from "./Icon";
import { PulseDot } from "./LiveIndicator";
import { Card } from "./Surfaces";
import { Text } from "./Text";

function Shimmer({ delay }: { delay: number }) {
  const { colors } = useTheme();
  const x = useSharedValue(0);
  useEffect(() => {
    x.set(withDelay(delay, withRepeat(withTiming(1, { duration: 1100, easing: Easing.inOut(Easing.quad) }), -1, false)));
  }, [x, delay]);
  const style = useAnimatedStyle(() => ({ left: `${-40 + x.get() * 140}%` }));
  return (
    <View style={[styles.track, { backgroundColor: colors.surfaceAlt }]}>
      <Animated.View style={[styles.shimmer, { backgroundColor: colors.ink }, style]} />
    </View>
  );
}

export function SearchProgress({ channels }: { channels: string[] }) {
  const { colors } = useTheme();
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => setElapsed(Date.now() - started), 50);
    return () => clearInterval(timer);
  }, []);
  return (
    <Animated.View entering={FadeIn.duration(200)}>
      <Card style={styles.card}>
        <View style={styles.head}>
          <PulseDot color={colors.ink} />
          <Text variant="headline" style={styles.flex}>
            Searching {channels.length} channels in parallel
          </Text>
          <Text variant="caption" tint="muted" style={styles.mono}>
            {elapsed} ms
          </Text>
        </View>
        {channels.map((channel, index) => (
          <Animated.View key={channel} entering={FadeInDown.delay(index * 90).springify().damping(18)} style={styles.row}>
            <View style={[styles.iconWrap, { backgroundColor: colors.surfaceAlt }]}>
              <Icon name={channelIcon(channel)} size={14} color={colors.ink} />
            </View>
            <Text variant="caption" weight="600" style={styles.label}>
              {channelLabel(channel)}
            </Text>
            <Shimmer delay={index * 120} />
          </Animated.View>
        ))}
        <Text variant="caption" tint="muted">
          Then rank fusion, verification against reviewed criteria, and grouping by notice.
        </Text>
      </Card>
    </Animated.View>
  );
}

export function SearchTrace({ response, notices }: { response: SearchResponse; notices: number }) {
  const { colors, tones } = useTheme();
  const stages = traceStages(response);
  const slowest = Math.max(1, ...stages.map((s) => s.ms));
  const exact = response.exact as { matches?: number; strict?: number; relaxed?: number; queried?: string[] };
  const candidates = response.channels.reduce((sum, c) => sum + c.hits, 0) + (exact.matches ?? 0);
  return (
    <Animated.View entering={FadeInDown.springify().damping(18)}>
      <Card style={styles.card}>
        <View style={styles.head}>
          <Icon name="flash" size={15} color={colors.ink} />
          <Text variant="headline" style={styles.flex}>
            How this search ran
          </Text>
          <Text variant="headline" style={styles.mono}>
            {Math.round(response.timings_ms.total ?? 0)} ms
          </Text>
        </View>
        <View style={styles.chips}>
          {(exact.queried ?? []).length ? (
            <Chip icon="finger-print-outline" text={`Exact ID · ${exact.strict ?? 0} strict, ${exact.relaxed ?? 0} relaxed`} />
          ) : null}
          {response.channels.map((channel) => (
            <Chip
              key={channel.name}
              icon={channelIcon(channel.name)}
              text={`${channelLabel(channel.name)} · ${channel.hits} hits · w ${Math.round((response.normalized_weights[channel.name] ?? channel.weight) * 100)}%`}
              tone={channel.status === "ok" ? undefined : tones.matched.fg}
            />
          ))}
        </View>
        {stages.map((stage, index) => (
          <View key={stage.key} style={styles.row}>
            <Text variant="caption" weight="600" style={styles.stageLabel}>
              {stage.label}
            </Text>
            <AnimatedFill fraction={stage.ms / slowest} delay={120 + index * 90} color={colors.ink} />
            <Text variant="caption" tint="muted" style={[styles.mono, styles.ms]}>
              {stage.ms < 1 ? stage.ms.toFixed(2) : Math.round(stage.ms)} ms
            </Text>
          </View>
        ))}
        <Text variant="caption" tint="muted">
          {candidates} channel hits fused into {response.results.length} products across {notices} notices
          {(response.widening as { triggered?: boolean }).triggered ? " · search widened for more recall" : ""}.
        </Text>
      </Card>
    </Animated.View>
  );
}

function Chip({ icon, text, tone }: { icon: IconName; text: string; tone?: string }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.chip, { backgroundColor: colors.surfaceAlt }]}>
      <Icon name={icon} size={12} color={tone ?? colors.ink} />
      <Text variant="caption" weight="600" color={tone}>
        {text}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { gap: space.md },
  head: { flexDirection: "row", alignItems: "center", gap: space.sm },
  flex: { flex: 1 },
  mono: { fontFamily: "Menlo" },
  row: { flexDirection: "row", alignItems: "center", gap: space.md },
  iconWrap: { width: 26, height: 26, borderRadius: 13, alignItems: "center", justifyContent: "center" },
  label: { width: 110 },
  stageLabel: { width: 118 },
  ms: { width: 58, textAlign: "right" },
  track: { flex: 1, height: 8, borderRadius: radius.pill, overflow: "hidden" },
  shimmer: { position: "absolute", top: 0, bottom: 0, width: "40%", borderRadius: radius.pill, opacity: 0.85 },
  fill: { height: "100%", borderRadius: radius.pill },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  chip: { flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 9, paddingVertical: 5, borderRadius: radius.pill },
});
