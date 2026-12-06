import { router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { FlatList, StyleSheet, View, useWindowDimensions } from "react-native";
import Animated, { FadeInRight } from "react-native-reanimated";
import { apiRequest, getApiBaseUrl } from "@/lib/api";
import { absoluteUrl } from "@/lib/config";
import { formatDate, formatRelative, isRecent } from "@/lib/format";
import { gridColumns, itemWidth, useLayout } from "@/lib/layout";
import { radius, space, useTheme } from "@/lib/theme";
import type { RecallFeed, RecallSummary } from "@/lib/types";
import { useResource } from "@/lib/useResource";
import { Icon } from "./Icon";
import { ProductImage, Skeleton } from "./Surfaces";
import { Clickable } from "./Clickable";
import { Text } from "./Text";

const AUTO_ADVANCE_MS = 4500;

export function LatestRecalls({ refreshKey, variant = "carousel" }: { refreshKey: string; variant?: "carousel" | "grid" }) {
  const { colors } = useTheme();
  const { width } = useWindowDimensions();
  const { contentWidth: gridWidth } = useLayout();
  const cardWidth = Math.min(300, width * 0.74);
  const step = cardWidth + space.md;
  const feed = useResource(() => apiRequest<RecallFeed>("/api/v1/recalls?limit=12"), [refreshKey]);
  const listRef = useRef<FlatList<RecallSummary>>(null);
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const [now] = useState(() => Date.now());
  const items = feed.data?.items ?? [];

  useEffect(() => {
    if (paused || items.length < 2) return;
    const timer = setInterval(() => {
      setIndex((current) => {
        const next = (current + 1) % items.length;
        listRef.current?.scrollToOffset({ offset: next * step, animated: true });
        return next;
      });
    }, AUTO_ADVANCE_MS);
    return () => clearInterval(timer);
  }, [paused, items.length, step]);

  if (feed.loading) {
    return (
      <View style={styles.row}>
        <Skeleton height={262} width={cardWidth} rounded={radius.lg} />
        <Skeleton height={262} width={cardWidth} rounded={radius.lg} />
      </View>
    );
  }
  if (!items.length) return null;

  if (variant === "grid") {
    const columns = gridColumns(gridWidth, 250, 4);
    const tile = itemWidth(gridWidth, columns, space.xl);
    return (
      <View style={styles.grid}>
        {gridWidth > 0
          ? items.slice(0, columns * 2).map((item, position) => (
              <Animated.View key={item.id} entering={FadeInRight.delay(Math.min(position, 8) * 50).springify().damping(18)} style={{ width: tile }}>
                <FeedCard item={item} now={now} />
              </Animated.View>
            ))
          : null}
      </View>
    );
  }

  return (
    <View>
      <FlatList
        ref={listRef}
        data={items}
        horizontal
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        snapToInterval={step}
        decelerationRate="fast"
        contentContainerStyle={styles.list}
        style={styles.bleed}
        onScrollBeginDrag={() => setPaused(true)}
        onMomentumScrollEnd={(event) => setIndex(Math.round(event.nativeEvent.contentOffset.x / step))}
        renderItem={({ item, index: position }) => (
          <Animated.View entering={FadeInRight.delay(Math.min(position, 4) * 80).springify().damping(18)} style={{ width: cardWidth, marginRight: space.md }}>
            <FeedCard item={item} now={now} />
          </Animated.View>
        )}
      />
      <View style={styles.dots}>
        {items.slice(0, 8).map((item, position) => (
          <View
            key={item.id}
            style={[styles.dot, { backgroundColor: position === index % 8 ? colors.ink : colors.hairline, width: position === index % 8 ? 16 : 6 }]}
          />
        ))}
      </View>
    </View>
  );
}

function FeedCard({ item, now }: { item: RecallSummary; now: number }) {
  const { colors, shadow, tones } = useTheme();
  const image = absoluteUrl(getApiBaseUrl(), item.image_url);
  const isNew = isRecent(item.recall_date, now);
  return (
    <Clickable
      onPress={() => router.push({ pathname: "/recall/[id]", params: { id: item.id } })}
      scaleTo={0.97}
      accessibilityLabel={`${item.title}. Recalled ${formatDate(item.recall_date)}`}
      style={[styles.card, shadow, { backgroundColor: colors.surface }]}
    >
      <View>
        <ProductImage uri={image} height={140} rounded={radius.lg} label={`Official photo for ${item.title}`} />
        <View style={[styles.datePill, { backgroundColor: isNew ? tones.matched.bg : colors.surface }]}>
          {isNew ? <Icon name="flash" size={10} color={tones.matched.fg} /> : null}
          <Text variant="micro" color={isNew ? tones.matched.fg : colors.ink}>
            {isNew ? "NEW · " : ""}
            {formatRelative(item.recall_date).toUpperCase()}
          </Text>
        </View>
      </View>
      <View style={styles.body}>
        <Text variant="headline" numberOfLines={2}>
          {item.title}
        </Text>
        <Text variant="caption" tint="soft" numberOfLines={2}>
          {item.hazard_summary || "Hazard not stated in the notice."}
        </Text>
        <Text variant="caption" tint="muted">
          {item.recall_number ? `No. ${item.recall_number} · ` : ""}
          {item.product_count} product{item.product_count === 1 ? "" : "s"}
        </Text>
      </View>
    </Clickable>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: "row", gap: space.md },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: space.xl },
  bleed: { marginHorizontal: -space.xl },
  list: { paddingHorizontal: space.xl, paddingVertical: space.sm },
  card: { borderRadius: radius.lg, height: 262 },
  body: { padding: space.md, gap: 4 },
  datePill: {
    position: "absolute",
    top: space.sm,
    left: space.sm,
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingHorizontal: 8,
    paddingVertical: 4,
    borderRadius: radius.pill,
  },
  dots: { flexDirection: "row", justifyContent: "center", gap: 5, marginTop: space.sm },
  dot: { height: 6, borderRadius: 3 },
});
