import { BlurView } from "expo-blur";
import { router } from "expo-router";
import { useEffect } from "react";
import { StyleSheet, View, type ViewStyle } from "react-native";
import Animated, { SlideInUp, SlideOutUp } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { statusCopy } from "@/lib/format";
import { useLayout } from "@/lib/layout";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { Tap, haptic } from "./Tap";
import { Text } from "./Text";

const VISIBLE_MS = 7000;

export function AlertToast() {
  const { incoming, dismissIncoming } = useSession();
  const { colors, tones, dark, shadow } = useTheme();
  const insets = useSafeAreaInsets();
  const { isWide } = useLayout();

  useEffect(() => {
    if (!incoming) return;
    haptic("warning");
    const timer = setTimeout(dismissIncoming, VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [incoming, dismissIncoming]);

  if (!incoming) return null;
  const copy = statusCopy(incoming.status);
  const tone = tones[copy.tone];
  return (
    <Animated.View
      key={incoming.id}
      entering={SlideInUp.springify().damping(16).stiffness(160)}
      exiting={SlideOutUp.duration(260)}
      style={[styles.wrap, isWide ? styles.wrapWide : { top: insets.top + space.sm }]}
      pointerEvents="box-none"
    >
      <Tap
        testID="alert-toast"
        onPress={() => {
          dismissIncoming();
          router.push({ pathname: "/recall/[id]", params: { id: incoming.recall_id } });
        }}
        scaleTo={0.98}
        accessibilityRole="alert"
        accessibilityLabel={`New recall alert. ${copy.short}: ${incoming.product_name}. Your item ${incoming.item_name}.`}
        style={[styles.card, shadow, { borderColor: colors.hairline }]}
      >
        <BlurView intensity={80} tint={dark ? "dark" : "light"} style={StyleSheet.absoluteFill} />
        <View style={[styles.icon, { backgroundColor: tone.bg }]}>
          <Icon name="bell.fill" size={18} color={tone.fg} />
        </View>
        <View style={styles.body}>
          <Text variant="micro" color={tone.fg}>
            NEW RECALL ALERT · {copy.short.toUpperCase()}
          </Text>
          <Text variant="headline" numberOfLines={1}>
            {incoming.product_name}
          </Text>
          <Text variant="caption" tint="soft" numberOfLines={1}>
            Matches your item: {incoming.item_name}
          </Text>
        </View>
        <Tap onPress={dismissIncoming} haptic="selection" accessibilityLabel="Dismiss alert" hitSlop={12} style={styles.close}>
          <Icon name="xmark" size={12} color={colors.inkMuted} weight="bold" />
        </Tap>
      </Tap>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  wrap: { position: "absolute", left: space.md, right: space.md, zIndex: 100 },
  wrapWide: { top: space.xxl, left: "auto", right: space.xxl, width: 420 } as unknown as ViewStyle,
  card: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    padding: space.md,
    borderRadius: radius.lg,
    overflow: "hidden",
    borderWidth: StyleSheet.hairlineWidth,
  },
  icon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  body: { flex: 1, gap: 2 },
  close: { padding: 4 },
});
