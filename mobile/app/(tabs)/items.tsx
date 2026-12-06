import { Image } from "expo-image";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { FlatList, RefreshControl, StyleSheet, Switch, View } from "react-native";
import Animated, { FadeInDown, LinearTransition } from "react-native-reanimated";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { SignedOut } from "@/components/SignedOut";
import { Banner, EmptyState, Skeleton } from "@/components/Surfaces";
import { Tap, haptic } from "@/components/Tap";
import { Text } from "@/components/Text";
import { apiRequest, describeError, getApiBaseUrl } from "@/lib/api";
import { absoluteUrl } from "@/lib/config";
import { WIDE_PAGE, itemWidth, useLayout } from "@/lib/layout";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import type { InventoryItem, InventoryPage } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export default function ItemsScreen() {
  const { me, ready } = useSession();
  if (ready && !me) {
    return <SignedOut icon="shippingbox.fill" title="Keep track of what you own" body="Add products once and RecallShield checks every new notice against them — only for items you opt in." />;
  }
  return <ItemsList />;
}

function ItemsList() {
  const { colors } = useTheme();
  const { isWide, contentWidth } = useLayout();
  const cell = itemWidth(contentWidth, 2, space.xl);
  const { me, refresh: refreshMe } = useSession();
  const [toggleError, setToggleError] = useState<string | null>(null);
  const items = useResource(() => apiRequest<InventoryPage>("/api/v1/inventory?limit=50"), [me?.id]);

  const { refresh: refreshOnFocus } = items;
  useFocusEffect(
    useCallback(() => {
      void refreshOnFocus();
    }, [refreshOnFocus]),
  );

  async function toggle(item: InventoryItem, optIn: boolean) {
    haptic("selection");
    setToggleError(null);
    items.setData((page) => page && { ...page, items: page.items.map((i) => (i.id === item.id ? { ...i, opt_in: optIn } : i)) });
    try {
      const updated = await apiRequest<InventoryItem>(`/api/v1/inventory/${item.id}`, {
        method: "PATCH",
        json: { opt_in: optIn, expected_revision: item.revision },
      });
      items.setData((page) => page && { ...page, items: page.items.map((i) => (i.id === item.id ? updated : i)) });
      void refreshMe();
    } catch (error) {
      items.setData((page) => page && { ...page, items: page.items.map((i) => (i.id === item.id ? item : i)) });
      setToggleError(describeError(error));
    }
  }

  const list = items.data?.items ?? [];
  const flagged = list.filter((i) => i.active_matches > 0).length;

  return (
    <FlatList
      data={list}
      keyExtractor={(item) => item.id}
      contentInsetAdjustmentBehavior="automatic"
      style={{ backgroundColor: colors.bg }}
      key={isWide ? "wide" : "narrow"}
      numColumns={isWide ? 2 : 1}
      columnWrapperStyle={isWide ? styles.columns : undefined}
      contentContainerStyle={isWide ? WIDE_PAGE : styles.content}
      refreshControl={<RefreshControl refreshing={items.refreshing} onRefresh={() => void items.refresh()} tintColor={colors.inkMuted} />}
      ItemSeparatorComponent={() => <View style={{ height: isWide ? space.xl : space.md }} />}
      ListHeaderComponent={
        <View style={styles.header}>
          <View style={styles.titleRow}>
            <View style={styles.flex}>
              <Text variant="display">My items</Text>
              <Text variant="callout" tint="soft">
                {list.length ? `${list.length} item${list.length === 1 ? "" : "s"}${flagged ? ` · ${flagged} with candidate notices` : ""}` : "Your private product list"}
              </Text>
            </View>
            <Tap testID="add-item" onPress={() => router.push("/item/new")} accessibilityLabel="Add item" haptic="medium" style={[styles.add, { backgroundColor: colors.primary }]}>
              <Icon name="plus" size={20} color={colors.onPrimary} weight="bold" />
            </Tap>
          </View>
          {items.error ? (
            <Banner tone="matched" icon="wifi.exclamationmark" action={{ label: "Retry", onPress: () => void items.reload() }}>
              {items.error}
            </Banner>
          ) : null}
          {toggleError ? <Banner tone="matched">{toggleError}</Banner> : null}
        </View>
      }
      ListEmptyComponent={
        items.loading ? (
          <View style={styles.skeletons}>
            {[0, 1, 2].map((key) => (
              <Skeleton key={key} height={96} rounded={radius.lg} />
            ))}
          </View>
        ) : items.error ? undefined : (
          <EmptyState icon="shippingbox.fill" title="No items yet" body="Add a product with its model or UPC. Opted-in items are checked against every new notice.">
            <Button label="Add your first item" icon="plus" onPress={() => router.push("/item/new")} />
          </EmptyState>
        )
      }
      renderItem={({ item, index }) => (isWide ? <View style={{ width: cell }}><ItemRow item={item} index={index} onToggle={(value) => void toggle(item, value)} /></View> : <ItemRow item={item} index={index} onToggle={(value) => void toggle(item, value)} />)}
    />
  );
}

function ItemRow({ item, index, onToggle }: { item: InventoryItem; index: number; onToggle: (value: boolean) => void }) {
  const { colors, shadow, tones } = useTheme();
  const image = absoluteUrl(getApiBaseUrl(), item.image_url);
  const detail = [item.brand, item.model].filter(Boolean).join(" · ") || item.description || "No identifiers";
  return (
    <Animated.View entering={FadeInDown.delay(Math.min(index, 8) * 40).springify().damping(18)} layout={LinearTransition}>
      <View style={[styles.row, shadow, { backgroundColor: colors.surface }]}>
        <Tap
          onPress={() => router.push({ pathname: "/item/[id]", params: { id: item.id } })}
          scaleTo={0.985}
          accessibilityLabel={`${item.name}. ${detail}`}
          style={styles.rowMain}
        >
          <View style={[styles.thumb, { backgroundColor: colors.surfaceAlt }]}>
            {image ? (
              <Image source={{ uri: image }} style={StyleSheet.absoluteFill} contentFit="cover" transition={200} />
            ) : (
              <Icon name="shippingbox.fill" size={22} color={colors.inkMuted} />
            )}
          </View>
          <View style={styles.flex}>
            <Text variant="headline" numberOfLines={1}>
              {item.name}
            </Text>
            <Text variant="caption" tint="soft" numberOfLines={1}>
              {detail}
            </Text>
            <View style={styles.badges}>
              {item.active_matches > 0 ? (
                <View style={[styles.badge, { backgroundColor: tones.weak.bg }]}>
                  <Icon name="doc.text" size={11} color={tones.weak.fg} />
                  <Text variant="micro" color={tones.weak.fg}>
                    {item.active_matches} CANDIDATE{item.active_matches === 1 ? "" : "S"}
                  </Text>
                </View>
              ) : null}
              <Text variant="micro" tint="muted">
                {item.active_matches > 0 ? "· " : ""}
                {item.opt_in ? "WATCHING" : "NOT WATCHED"}
              </Text>
              {item.is_synthetic ? (
                <Text variant="micro" tint="muted">
                  · DEMO
                </Text>
              ) : null}
            </View>
          </View>
        </Tap>
        <Switch value={item.opt_in} onValueChange={onToggle} trackColor={{ true: colors.primary, false: colors.surfaceAlt }} thumbColor="#FFFFFF" accessibilityLabel={`Watch ${item.name} for new notices`} />
      </View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  columns: { gap: space.xl },
  content: { padding: space.xl, paddingTop: space.md, paddingBottom: 120 },
  header: { gap: space.md, marginBottom: space.xl },
  titleRow: { flexDirection: "row", alignItems: "flex-end", gap: space.md },
  add: { width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1, gap: 2 },
  skeletons: { gap: space.md },
  row: { flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md, borderRadius: radius.lg },
  rowMain: { flex: 1, flexDirection: "row", alignItems: "center", gap: space.md },
  thumb: { width: 64, height: 64, borderRadius: radius.md, alignItems: "center", justifyContent: "center", overflow: "hidden" },
  badges: { flexDirection: "row", alignItems: "center", gap: 4, marginTop: 4 },
  badge: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 7, paddingVertical: 3, borderRadius: radius.pill },
});
