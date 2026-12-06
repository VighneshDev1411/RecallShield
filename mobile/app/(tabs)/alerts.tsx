import { router, useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { FlatList, RefreshControl, StyleSheet, View } from "react-native";
import Animated, { FadeInDown, LinearTransition } from "react-native-reanimated";
import { Icon } from "@/components/Icon";
import { LiveIndicator } from "@/components/LiveIndicator";
import { SignedOut } from "@/components/SignedOut";
import { Banner, EmptyState, Segmented, Skeleton } from "@/components/Surfaces";
import { Tap } from "@/components/Tap";
import { Text } from "@/components/Text";
import { apiRequest } from "@/lib/api";
import { formatDate, formatRelative, statusCopy } from "@/lib/format";
import { WIDE_PAGE, itemWidth, useLayout } from "@/lib/layout";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import type { NotificationItem, NotificationPage } from "@/lib/types";
import { useResource } from "@/lib/useResource";

type Filter = "unread" | "all";

export default function AlertsScreen() {
  const { me, ready } = useSession();
  if (ready && !me) {
    return <SignedOut icon="bell.fill" title="Alerts for your items" body="When a new official notice matches an item you opted in, it shows up here. Sign in to see yours." />;
  }
  return <AlertsList />;
}

function AlertsList() {
  const { colors } = useTheme();
  const { isWide, contentWidth } = useLayout();
  const cell = itemWidth(contentWidth, 2, space.xl);
  const { me, setUnread, alertsVersion, lastChecked } = useSession();
  const [filter, setFilter] = useState<Filter>("all");
  const feed = useResource(async () => {
    const page = await apiRequest<NotificationPage>(`/api/v1/notifications?limit=50${filter === "unread" ? "&unread=true" : ""}`);
    setUnread(page.unread_count);
    return page;
  }, [filter, me?.id]);

  const { refresh: refreshOnFocus } = feed;
  const seenVersion = useRef(alertsVersion);
  useEffect(() => {
    if (seenVersion.current === alertsVersion) return;
    seenVersion.current = alertsVersion;
    void refreshOnFocus();
  }, [alertsVersion, refreshOnFocus]);
  useFocusEffect(
    useCallback(() => {
      void refreshOnFocus();
    }, [refreshOnFocus]),
  );

  async function open(item: NotificationItem) {
    if (!item.read) {
      feed.setData((page) => page && { ...page, unread_count: Math.max(0, page.unread_count - 1), items: page.items.map((n) => (n.id === item.id ? { ...n, read: true } : n)) });
      setUnread(Math.max(0, (feed.data?.unread_count ?? 1) - 1));
      void apiRequest(`/api/v1/notifications/${item.id}`, { method: "PATCH", json: { read: true } }).catch(() => undefined);
    }
    router.push({ pathname: "/recall/[id]", params: { id: item.recall_id } });
  }

  const items = feed.data?.items ?? [];

  return (
    <FlatList
      data={items}
      keyExtractor={(item) => item.id}
      contentInsetAdjustmentBehavior="automatic"
      style={{ backgroundColor: colors.bg }}
      key={isWide ? "wide" : "narrow"}
      numColumns={isWide ? 2 : 1}
      columnWrapperStyle={isWide ? styles.columns : undefined}
      contentContainerStyle={isWide ? WIDE_PAGE : styles.content}
      refreshControl={<RefreshControl refreshing={feed.refreshing} onRefresh={() => void feed.refresh()} tintColor={colors.inkMuted} />}
      ItemSeparatorComponent={() => <View style={{ height: isWide ? space.xl : space.md }} />}
      ListHeaderComponent={
        <View style={styles.header}>
          <Text variant="display">Alerts</Text>
          <LiveIndicator label="Live" since={lastChecked} />
          <Text variant="callout" tint="soft">
            {feed.data ? (feed.data.unread_count ? `${feed.data.unread_count} unread` : "You're all caught up") : "Matches for your opted-in items"}
          </Text>
          <Segmented<Filter> options={[{ id: "all", label: "All" }, { id: "unread", label: "Unread" }]} value={filter} onChange={setFilter} />
          {feed.error ? (
            <Banner tone="matched" icon="wifi.exclamationmark" action={{ label: "Retry", onPress: () => void feed.reload() }}>
              {feed.error}
            </Banner>
          ) : null}
        </View>
      }
      ListEmptyComponent={
        feed.loading ? (
          <View style={styles.skeletons}>
            {[0, 1, 2].map((key) => (
              <Skeleton key={key} height={110} rounded={radius.lg} />
            ))}
          </View>
        ) : feed.error ? undefined : (
          <EmptyState
            icon="bell.fill"
            title={filter === "unread" ? "Nothing unread" : "No alerts yet"}
            body="Alerts appear only when strict identifier evidence links a new notice to an opted-in item."
          />
        )
      }
      renderItem={({ item, index }) => (isWide ? <View style={{ width: cell }}><AlertRow item={item} index={index} onPress={() => void open(item)} /></View> : <AlertRow item={item} index={index} onPress={() => void open(item)} />)}
    />
  );
}

function AlertRow({ item, index, onPress }: { item: NotificationItem; index: number; onPress: () => void }) {
  const { colors, shadow, tones } = useTheme();
  const copy = statusCopy(item.status);
  const tone = tones[copy.tone];
  return (
    <Animated.View entering={FadeInDown.delay(Math.min(index, 8) * 40).springify().damping(18)} layout={LinearTransition}>
      <Tap onPress={onPress} scaleTo={0.985} accessibilityLabel={`${copy.short}: ${item.product_name}, your item ${item.item_name}`} style={[styles.row, shadow, { backgroundColor: colors.surface }]}>
        <View style={[styles.icon, { backgroundColor: tone.bg }]}>
          <Icon name={copy.symbol} size={20} color={tone.fg} />
        </View>
        <View style={styles.flex}>
          <View style={styles.topLine}>
            <Text variant="caption" color={tone.fg} weight="700" style={styles.flex}>
              {copy.short}
            </Text>
            <Text variant="caption" tint="muted">
              {formatRelative(item.created_at)}
            </Text>
            {!item.read ? <View style={[styles.unread, { backgroundColor: colors.accent }]} /> : null}
          </View>
          <Text variant="headline" numberOfLines={2}>
            {item.product_name}
          </Text>
          <Text variant="caption" tint="soft" numberOfLines={1}>
            Your item: {item.item_name}
            {item.item_is_synthetic ? " (demo)" : ""}
          </Text>
          <Text variant="caption" tint="muted" numberOfLines={1}>
            {formatDate(item.recall_date)}
            {item.recall_number ? ` · No. ${item.recall_number}` : ""}
            {item.superseded ? " · superseded" : ""}
          </Text>
        </View>
      </Tap>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  columns: { gap: space.xl },
  content: { padding: space.xl, paddingTop: space.md, paddingBottom: 120 },
  header: { gap: space.sm, marginBottom: space.xl },
  skeletons: { gap: space.md },
  row: { flexDirection: "row", gap: space.md, padding: space.lg, borderRadius: radius.lg },
  icon: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1, gap: 3 },
  topLine: { flexDirection: "row", alignItems: "center", gap: space.sm },
  unread: { width: 8, height: 8, borderRadius: 4 },
});
