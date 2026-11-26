import { router } from "expo-router";
import { StyleSheet, View } from "react-native";
import Animated, { FadeInDown } from "react-native-reanimated";
import { getApiBaseUrl } from "@/lib/api";
import { absoluteUrl } from "@/lib/config";
import { fieldLabel, formatDate, statusCopy } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import type { SearchResult } from "@/lib/types";
import { Icon } from "./Icon";
import { StatusPill } from "./StatusPill";
import { ProductImage } from "./Surfaces";
import { Tap } from "./Tap";
import { Text } from "./Text";

export function ResultCard({ results, index }: { results: SearchResult[]; index: number }) {
  const { colors, shadow } = useTheme();
  const primary = results[0]!;
  const image = absoluteUrl(getApiBaseUrl(), primary.image_url);
  const copyLabel = statusCopy(primary.match_status).short;
  const models = primary.model_display.length ? primary.model_display.slice(0, 3).join(", ") : "Models not listed";
  return (
    <Animated.View
      entering={FadeInDown.delay(Math.min(index, 6) * 60).springify().damping(18)}
      style={[styles.card, shadow, { backgroundColor: colors.surface }]}
    >
      <Tap
        testID={`result-${primary.product_id}`}
        onPress={() => router.push({ pathname: "/recall/[id]", params: { id: primary.recall_id, product: primary.product_id } })}
        scaleTo={0.985}
        accessibilityLabel={`${copyLabel}. ${primary.title}. ${primary.notice_title}`}
        accessibilityHint="Opens the recall notice details"
      >
        <View>
          <ProductImage uri={image} height={210} rounded={radius.lg} label={`Official photo for ${primary.title}`} />
          <View style={styles.pill}>
            <StatusPill status={primary.match_status} floating />
          </View>
          {primary.exact_match ? (
            <View style={[styles.exact, { backgroundColor: colors.primary }]}>
              <Icon name="number" size={12} color={colors.onPrimary} weight="bold" />
              <Text variant="micro" color={colors.onPrimary}>
                {primary.exact_match === "strict" ? "EXACT ID" : "ID VARIANT"}
              </Text>
            </View>
          ) : null}
        </View>
        <View style={styles.body}>
          <View style={styles.titleRow}>
            <Text variant="headline" numberOfLines={2} style={styles.title}>
              {primary.title}
            </Text>
            <Icon name="chevron.right" size={14} color={colors.inkMuted} weight="semibold" />
          </View>
          <Text variant="callout" tint="soft" numberOfLines={2}>
            {primary.notice_title}
          </Text>
          <View style={styles.meta}>
            <Text variant="caption" tint="muted">
              {formatDate(primary.recall_date)}
            </Text>
            <View style={[styles.dot, { backgroundColor: colors.inkMuted }]} />
            <Text variant="caption" tint="muted">
              {primary.recall_number ? `No. ${primary.recall_number}` : "No number"}
            </Text>
            <View style={[styles.dot, { backgroundColor: colors.inkMuted }]} />
            <Text variant="caption" tint="muted" numberOfLines={1} style={styles.models}>
              {models}
            </Text>
          </View>
          {primary.hazard_summary ? (
            <View style={[styles.hazard, { backgroundColor: colors.surfaceAlt }]}>
              <Icon name="bolt.fill" size={13} color={colors.ink} />
              <Text variant="caption" numberOfLines={2} style={styles.hazardText}>
                {primary.hazard_summary}
              </Text>
            </View>
          ) : null}
          {primary.missing_fields.length ? (
            <Text variant="caption" tint="soft">
              To verify: {primary.missing_fields.map((field) => fieldLabel(field).toLowerCase()).join(", ")}
            </Text>
          ) : null}
        </View>
      </Tap>
      <View style={styles.actions}>
        <Tap
          onPress={() => router.push({ pathname: "/why/[productId]", params: { productId: primary.product_id } })}
          haptic="selection"
          accessibilityLabel={`Why ${primary.title} matched`}
          style={[styles.why, { borderColor: colors.hairline }]}
        >
          <Icon name="sparkles" size={13} color={colors.ink} />
          <Text variant="caption" weight="700">
            Why this matched
          </Text>
        </Tap>
        {results.length > 1 ? (
          <Text variant="caption" tint="muted">
            +{results.length - 1} more variant{results.length > 2 ? "s" : ""}
          </Text>
        ) : null}
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  card: { borderRadius: radius.lg },
  pill: { position: "absolute", top: space.md, left: space.md },
  exact: {
    position: "absolute",
    top: space.md,
    right: space.md,
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 5,
    borderRadius: radius.pill,
  },
  body: { padding: space.lg, gap: 6 },
  titleRow: { flexDirection: "row", alignItems: "flex-start", gap: space.sm },
  title: { flex: 1 },
  meta: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 2 },
  dot: { width: 3, height: 3, borderRadius: 2 },
  models: { flexShrink: 1, fontFamily: "Menlo" },
  hazard: { flexDirection: "row", gap: space.sm, padding: space.md, borderRadius: radius.sm, marginTop: 6, alignItems: "flex-start" },
  hazardText: { flex: 1 },
  actions: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: space.lg, paddingBottom: space.lg },
  why: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    paddingHorizontal: space.md,
    paddingVertical: 8,
    borderRadius: radius.pill,
    borderWidth: 1,
  },
});
