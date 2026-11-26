import { Image } from "expo-image";
import { useEffect, useState, type ReactNode } from "react";
import { StyleSheet, View, type LayoutChangeEvent, type StyleProp, type ViewStyle } from "react-native";
import Animated, {
  Easing,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSpring,
  withTiming,
} from "react-native-reanimated";
import { radius, space, useTheme, type StatusTones } from "@/lib/theme";
import { Icon } from "./Icon";
import { Tap, haptic } from "./Tap";
import { Text } from "./Text";

export function Card({ children, style, padded = true }: { children: ReactNode; style?: StyleProp<ViewStyle>; padded?: boolean }) {
  const { colors, shadow } = useTheme();
  return (
    <View style={[styles.card, shadow, { backgroundColor: colors.surface }, padded ? styles.padded : null, style]}>
      {children}
    </View>
  );
}

export function Banner({
  tone = "verify",
  icon = "info.circle",
  title,
  children,
  action,
}: {
  tone?: keyof StatusTones;
  icon?: string;
  title?: string;
  children?: ReactNode;
  action?: { label: string; onPress: () => void };
}) {
  const { tones } = useTheme();
  const t = tones[tone];
  return (
    <View accessibilityRole="alert" style={[styles.banner, { backgroundColor: t.bg, borderColor: t.border }]}>
      <Icon name={icon} size={18} color={t.fg} weight="semibold" />
      <View style={styles.bannerBody}>
        {title ? (
          <Text variant="headline" color={t.fg}>
            {title}
          </Text>
        ) : null}
        {typeof children === "string" ? (
          <Text variant="callout" color={t.fg}>
            {children}
          </Text>
        ) : (
          children
        )}
        {action ? (
          <Tap onPress={action.onPress} style={styles.bannerAction} haptic="light">
            <Text variant="caption" color={t.fg} weight="700" style={styles.underline}>
              {action.label}
            </Text>
          </Tap>
        ) : null}
      </View>
    </View>
  );
}

export function Skeleton({ height, width = "100%", rounded = radius.md, style }: { height: number; width?: number | `${number}%`; rounded?: number; style?: StyleProp<ViewStyle> }) {
  const { colors } = useTheme();
  const opacity = useSharedValue(0.55);
  useEffect(() => {
    opacity.set(withRepeat(withTiming(1, { duration: 850, easing: Easing.inOut(Easing.quad) }), -1, true));
  }, [opacity]);
  const animated = useAnimatedStyle(() => ({ opacity: opacity.get() }));
  return <Animated.View style={[{ height, width, borderRadius: rounded, backgroundColor: colors.surfaceAlt }, animated, style]} />;
}

export function ResultSkeleton() {
  return (
    <Card padded={false}>
      <Skeleton height={190} rounded={radius.lg} style={{ borderBottomLeftRadius: 0, borderBottomRightRadius: 0 }} />
      <View style={{ padding: space.lg, gap: space.sm }}>
        <Skeleton height={18} width="70%" />
        <Skeleton height={14} width="92%" />
        <Skeleton height={14} width="40%" />
      </View>
    </Card>
  );
}

export function EmptyState({ icon, title, body, children }: { icon: string; title: string; body: string; children?: ReactNode }) {
  const { colors } = useTheme();
  return (
    <View style={styles.empty}>
      <View style={[styles.emptyIcon, { backgroundColor: colors.surfaceAlt }]}>
        <Icon name={icon} size={28} color={colors.ink} weight="semibold" />
      </View>
      <Text variant="heading" align="center">
        {title}
      </Text>
      <Text variant="callout" tint="soft" align="center" style={styles.emptyBody}>
        {body}
      </Text>
      {children ? <View style={styles.emptyActions}>{children}</View> : null}
    </View>
  );
}

export function SectionTitle({ title, action }: { title: string; action?: { label: string; onPress: () => void } }) {
  return (
    <View style={styles.sectionTitle}>
      <Text variant="heading">{title}</Text>
      {action ? (
        <Tap onPress={action.onPress} haptic="selection" hitSlop={8}>
          <Text variant="caption" weight="700" style={styles.underline}>
            {action.label}
          </Text>
        </Tap>
      ) : null}
    </View>
  );
}

export function Segmented<T extends string>({ options, value, onChange }: { options: { id: T; label: string }[]; value: T; onChange: (value: T) => void }) {
  const { colors, shadowSoft } = useTheme();
  const [width, setWidth] = useState(0);
  const index = Math.max(0, options.findIndex((o) => o.id === value));
  const segment = width / options.length;
  const offset = useSharedValue(0);
  useEffect(() => {
    offset.set(withSpring(index * segment, { damping: 20, stiffness: 260 }));
  }, [index, segment, offset]);
  const thumb = useAnimatedStyle(() => ({ transform: [{ translateX: offset.get() }] }));
  return (
    <View
      accessibilityRole="tablist"
      onLayout={(event: LayoutChangeEvent) => setWidth(event.nativeEvent.layout.width - 8)}
      style={[styles.segmented, { backgroundColor: colors.surfaceAlt }]}
    >
      {width > 0 ? (
        <Animated.View style={[styles.thumb, shadowSoft, { width: segment, backgroundColor: colors.surface }, thumb]} />
      ) : null}
      {options.map((option) => (
        <Tap
          key={option.id}
          accessibilityRole="tab"
          accessibilityState={{ selected: option.id === value }}
          haptic="none"
          scaleTo={1}
          onPress={() => {
            haptic("selection");
            onChange(option.id);
          }}
          style={styles.segment}
        >
          <Text variant="caption" weight="700" tint={option.id === value ? "ink" : "muted"}>
            {option.label}
          </Text>
        </Tap>
      ))}
    </View>
  );
}

export function ProductImage({ uri, height = 200, rounded = radius.lg, label }: { uri: string | null; height?: number; rounded?: number; label: string }) {
  const { colors } = useTheme();
  if (!uri) {
    return (
      <View style={[styles.imageEmpty, { height, borderRadius: rounded, backgroundColor: colors.surfaceAlt }]}>
        <Icon name="photo" size={26} color={colors.inkMuted} />
        <Text variant="caption" tint="muted">
          No official image
        </Text>
      </View>
    );
  }
  return (
    <View style={[styles.imageWrap, { height, borderRadius: rounded }]}>
      <Image
        source={{ uri }}
        accessibilityLabel={label}
        contentFit="contain"
        transition={220}
        style={StyleSheet.absoluteFill}
        recyclingKey={uri}
      />
    </View>
  );
}

export function Avatar({ text, size = 44 }: { text: string; size?: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" }}>
      <Text variant="headline" color={colors.onPrimary} style={{ fontSize: size * 0.38 }}>
        {text}
      </Text>
    </View>
  );
}

export function Row({ icon, title, value, onPress, last }: { icon: string; title: string; value?: string; onPress?: () => void; last?: boolean }) {
  const { colors } = useTheme();
  const content = (
    <View style={[styles.row, !last ? { borderBottomColor: colors.hairline, borderBottomWidth: StyleSheet.hairlineWidth } : null]}>
      <View style={[styles.rowIcon, { backgroundColor: colors.surfaceAlt }]}>
        <Icon name={icon} size={16} color={colors.ink} />
      </View>
      <Text variant="body" style={styles.rowTitle}>
        {title}
      </Text>
      {value ? (
        <Text variant="callout" tint="muted" numberOfLines={1} style={styles.rowValue}>
          {value}
        </Text>
      ) : null}
      {onPress ? <Icon name="chevron.right" size={13} color={colors.inkMuted} weight="semibold" /> : null}
    </View>
  );
  if (!onPress) return content;
  return (
    <Tap onPress={onPress} scaleTo={0.99} haptic="selection" accessibilityLabel={title}>
      {content}
    </Tap>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg },
  padded: { padding: space.lg },
  banner: {
    flexDirection: "row",
    gap: space.md,
    padding: space.lg,
    borderRadius: radius.md,
    borderWidth: StyleSheet.hairlineWidth,
  },
  bannerBody: { flex: 1, gap: 4 },
  bannerAction: { marginTop: 4, alignSelf: "flex-start" },
  underline: { textDecorationLine: "underline" },
  empty: { alignItems: "center", paddingVertical: space.xxxl, paddingHorizontal: space.xxl, gap: space.sm },
  emptyIcon: { width: 64, height: 64, borderRadius: 32, alignItems: "center", justifyContent: "center", marginBottom: space.sm },
  emptyBody: { maxWidth: 320 },
  emptyActions: { marginTop: space.lg, alignSelf: "stretch", gap: space.sm },
  sectionTitle: { flexDirection: "row", justifyContent: "space-between", alignItems: "baseline" },
  segmented: { flexDirection: "row", borderRadius: radius.pill, padding: 4, height: 44 },
  thumb: { position: "absolute", top: 4, left: 4, bottom: 4, borderRadius: radius.pill },
  segment: { flex: 1, alignItems: "center", justifyContent: "center" },
  imageEmpty: { alignItems: "center", justifyContent: "center", gap: 6 },
  imageWrap: { backgroundColor: "#FFFFFF", overflow: "hidden" },
  row: { flexDirection: "row", alignItems: "center", gap: space.md, paddingVertical: 14 },
  rowIcon: { width: 32, height: 32, borderRadius: 10, alignItems: "center", justifyContent: "center" },
  rowTitle: { flex: 1 },
  rowValue: { maxWidth: "45%" },
});
