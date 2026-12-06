import { BlurView } from "expo-blur";
import { Image } from "expo-image";
import { useLocalSearchParams } from "expo-router";
import * as WebBrowser from "expo-web-browser";
import { useState } from "react";
import { FlatList, Platform, Share, StyleSheet, View, useWindowDimensions, type ViewStyle } from "react-native";
import Animated, {
  Extrapolation,
  FadeIn,
  FadeInDown,
  interpolate,
  useAnimatedScrollHandler,
  useAnimatedStyle,
  useSharedValue,
} from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { StatusPill } from "@/components/StatusPill";
import { Card, EmptyState, Skeleton } from "@/components/Surfaces";
import { Tap } from "@/components/Tap";
import { Text } from "@/components/Text";
import { apiRequest, getApiBaseUrl } from "@/lib/api";
import { absoluteUrl } from "@/lib/config";
import { formatDate, formatRelative } from "@/lib/format";
import { CONTENT_MAX, PAGE_PADDING, useLayout } from "@/lib/layout";
import { useSearch } from "@/lib/search";
import { radius, space, useTheme } from "@/lib/theme";
import type { ProductOut, RecallDetail } from "@/lib/types";
import { useResource } from "@/lib/useResource";
import { goBack } from "@/lib/navigation";

const HERO = 340;
const GALLERY_WIDTH = 480;

const stickyTop = { position: "sticky", top: 24 } as unknown as ViewStyle;

export default function RecallScreen() {
  const { id, product } = useLocalSearchParams<{ id: string; product?: string }>();
  const { colors, dark, shadow } = useTheme();
  const insets = useSafeAreaInsets();
  const { width } = useWindowDimensions();
  const { response } = useSearch();
  const [page, setPage] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [copied, setCopied] = useState(false);
  const { isWide } = useLayout();
  const recall = useResource(() => apiRequest<RecallDetail>(`/api/v1/recalls/${id}`), [id]);
  const searchResult = product ? response?.results.find((r) => r.product_id === product) : undefined;
  const scrollY = useSharedValue(0);
  const onScroll = useAnimatedScrollHandler((event) => {
    scrollY.set(event.contentOffset.y);
  });
  const heroStyle = useAnimatedStyle(() => {
    const y = scrollY.get();
    return {
      transform: [
        { translateY: interpolate(y, [-HERO, 0, HERO], [-HERO / 2, 0, HERO * 0.45], Extrapolation.CLAMP) },
        { scale: interpolate(y, [-HERO, 0], [1.9, 1], Extrapolation.CLAMP) },
      ],
    };
  });
  const barStyle = useAnimatedStyle(() => ({
    opacity: interpolate(scrollY.get(), [HERO - 160, HERO - 70], [0, 1], Extrapolation.CLAMP),
  }));

  if (recall.loading) {
    return (
      <View style={[styles.screen, { backgroundColor: colors.bg }]}>
        <Skeleton height={HERO + insets.top} rounded={0} />
        <View style={styles.body}>
          <Skeleton height={28} width="85%" />
          <Skeleton height={16} width="50%" />
          <Skeleton height={120} />
        </View>
      </View>
    );
  }
  if (recall.error || !recall.data) {
    return (
      <View style={[styles.screen, styles.center, { backgroundColor: colors.bg }]}>
        <EmptyState icon="exclamationmark.triangle.fill" title="Couldn't load this notice" body={recall.error ?? "Unknown error"}>
          <Button label="Try again" onPress={() => void recall.reload()} />
        </EmptyState>
      </View>
    );
  }

  const data = recall.data;
  const images = data.images.map((image) => ({ ...image, uri: absoluteUrl(getApiBaseUrl(), image.url) })).filter((image) => image.uri);
  const products = [...data.products].sort((a, b) => Number(b.id === product) - Number(a.id === product));
  const sourceUrl = data.source_url;

  const detailsBody = (
    <>
      {searchResult ? <StatusPill status={searchResult.match_status} /> : null}
      <Text variant="title">{data.title}</Text>
      <View style={styles.metaRow}>
        <Meta icon="calendar" text={formatDate(data.recall_date)} />
        {data.recall_number ? <Meta icon="number" text={data.recall_number} /> : null}
        <Meta icon="server.rack" text={`${data.source.toUpperCase()} ${data.source_id}`} />
      </View>

      <View style={styles.highlights}>
        <Highlight icon="bolt.fill" title="Hazard" body={data.hazard_summary || "Not stated in the notice."} tone="matched" />
        <Highlight icon="checkmark.circle.fill" title="Remedy" body={data.remedy_summary || "Not stated in the notice."} tone="success" />
      </View>

      {data.description ? (
        <View style={[styles.section, { borderTopColor: colors.hairline }]}>
          <Text variant="heading">About this notice</Text>
          <Text variant="body" tint="soft" numberOfLines={expanded ? undefined : 5}>
            {data.description}
          </Text>
          <Tap onPress={() => setExpanded((v) => !v)} haptic="selection" style={styles.more}>
            <Text variant="headline" style={styles.underline}>
              {expanded ? "Show less" : "Show more"}
            </Text>
            <Icon name={expanded ? "chevron.up" : "chevron.right"} size={12} color={colors.ink} weight="bold" />
          </Tap>
        </View>
      ) : null}

      <View style={[styles.section, { borderTopColor: colors.hairline }]}>
        <Text variant="heading">
          {products.length} product{products.length === 1 ? "" : "s"} in this notice
        </Text>
        {products.map((item) => (
          <ProductBlock key={item.id} product={item} highlighted={item.id === product} />
        ))}
      </View>

      <View style={[styles.section, { borderTopColor: colors.hairline }]}>
        <Text variant="heading">Provenance</Text>
        <Text variant="caption" tint="muted">
          Revision {data.revision} · indexed revision {data.indexed_revision ?? "pending"} · synced {formatRelative(data.last_synced_at)}
        </Text>
        <Text variant="caption" tint="muted">
          RecallShield summarises the official notice. The notice itself is the authority.
        </Text>
      </View>
    </>
  );

  const shareNotice = () => {
    if (!sourceUrl) return;
    if (Platform.OS === "web") {
      const clipboard = (globalThis as unknown as { navigator?: { clipboard?: { writeText: (text: string) => Promise<void> } } }).navigator?.clipboard;
      void clipboard?.writeText(sourceUrl).then(() => setCopied(true));
      return;
    }
    void Share.share({ message: `${data.title} — ${sourceUrl}`, url: sourceUrl });
  };

  if (isWide) {
    const current = images[Math.min(page, Math.max(0, images.length - 1))];
    return (
      <Animated.ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.wideContent}>
        <View style={styles.widePage}>
          <Tap onPress={() => goBack()} haptic="selection" accessibilityLabel="Back" style={[styles.round, styles.backWide, shadow, { backgroundColor: colors.surface }]}>
            <Icon name="chevron.left" size={15} color={colors.ink} weight="bold" />
          </Tap>
          <View style={styles.wideRow}>
            <View style={[styles.wideSide, stickyTop]}>
              <View style={[styles.galleryWide, shadow, { backgroundColor: "#FFFFFF" }]}>
                {current ? (
                  <Image source={{ uri: current.uri! }} contentFit="contain" transition={200} style={styles.flex} accessibilityLabel={current.caption || "Official recall photo"} />
                ) : (
                  <View style={[styles.center, styles.flex, { backgroundColor: colors.surfaceAlt }]}>
                    <Icon name="photo" size={34} color={colors.inkMuted} />
                    <Text variant="caption" tint="muted">
                      No official images
                    </Text>
                  </View>
                )}
                {images.length > 1 ? (
                  <>
                    <Tap onPress={() => setPage((p) => (p - 1 + images.length) % images.length)} accessibilityLabel="Previous photo" style={[styles.galleryArrow, styles.galleryPrev, shadow, { backgroundColor: colors.surface }]}>
                      <Icon name="chevron.left" size={16} color={colors.ink} />
                    </Tap>
                    <Tap onPress={() => setPage((p) => (p + 1) % images.length)} accessibilityLabel="Next photo" style={[styles.galleryArrow, styles.galleryNext, shadow, { backgroundColor: colors.surface }]}>
                      <Icon name="chevron.right" size={16} color={colors.ink} />
                    </Tap>
                    <View style={styles.dotsWide}>
                      {images.map((image, index) => (
                        <View key={image.id} style={[styles.dotItem, { backgroundColor: index === page ? "#141414" : "rgba(20,20,20,0.25)", width: index === page ? 18 : 6 }]} />
                      ))}
                    </View>
                  </>
                ) : null}
              </View>
              <Card style={styles.actionsWide}>
                <View>
                  <Text variant="headline">Official notice</Text>
                  <Text variant="caption" tint="muted">
                    {sourceUrl ? "The notice on cpsc.gov is the authority." : "Link unavailable"}
                  </Text>
                </View>
                <Button label="Review notice" icon="safari" size="md" disabled={!sourceUrl} onPress={() => sourceUrl && void WebBrowser.openBrowserAsync(sourceUrl)} />
                {sourceUrl ? <Button label={copied ? "Link copied" : "Copy link"} icon={copied ? "checkmark" : "link"} size="md" variant="secondary" onPress={shareNotice} /> : null}
              </Card>
            </View>
            <Animated.View entering={FadeInDown.duration(320)} style={styles.wideMain}>
              {detailsBody}
            </Animated.View>
          </View>
        </View>
      </Animated.ScrollView>
    );
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.bg }]}>
      <Animated.ScrollView
        onScroll={onScroll}
        scrollEventThrottle={16}
        contentContainerStyle={{ paddingBottom: 140 + insets.bottom }}
        showsVerticalScrollIndicator={false}
      >
        <Animated.View style={[{ height: HERO + insets.top, backgroundColor: "#FFFFFF" }, heroStyle]}>
          {images.length ? (
            <FlatList
              data={images}
              horizontal
              pagingEnabled
              showsHorizontalScrollIndicator={false}
              keyExtractor={(image) => image.id}
              onMomentumScrollEnd={(event) => setPage(Math.round(event.nativeEvent.contentOffset.x / width))}
              renderItem={({ item }) => (
                <View style={{ width, height: HERO + insets.top, paddingTop: insets.top + 40, paddingBottom: 28, paddingHorizontal: space.xl }}>
                  <Image source={{ uri: item.uri! }} contentFit="contain" transition={250} style={styles.flex} accessibilityLabel={item.caption || "Official recall photo"} />
                </View>
              )}
            />
          ) : (
            <View style={[styles.center, styles.flex, { paddingTop: insets.top, backgroundColor: colors.surfaceAlt }]}>
              <Icon name="photo" size={34} color={colors.inkMuted} />
              <Text variant="caption" tint="muted">
                No official images
              </Text>
            </View>
          )}
          {images.length > 1 ? (
            <View style={styles.dots}>
              {images.map((image, index) => (
                <View key={image.id} style={[styles.dotItem, { backgroundColor: index === page ? "#141414" : "rgba(20,20,20,0.25)", width: index === page ? 18 : 6 }]} />
              ))}
            </View>
          ) : null}
        </Animated.View>

        <Animated.View entering={FadeInDown.duration(380)} style={[styles.sheet, { backgroundColor: colors.bg }]}>
          {detailsBody}
        </Animated.View>
      </Animated.ScrollView>

      <View style={[styles.topBar, { paddingTop: insets.top + 6 }]} pointerEvents="box-none">
        <Animated.View style={[StyleSheet.absoluteFill, barStyle]} pointerEvents="none">
          <BlurView intensity={70} tint={dark ? "dark" : "light"} style={StyleSheet.absoluteFill} />
          <View style={[StyleSheet.absoluteFill, styles.topBarLine, { borderBottomColor: colors.hairline }]} />
        </Animated.View>
        <Tap onPress={() => goBack()} haptic="selection" accessibilityLabel="Back" style={[styles.round, { backgroundColor: colors.surface }]}>
          <Icon name="chevron.left" size={15} color={colors.ink} weight="bold" />
        </Tap>
        <Animated.View style={[styles.topTitle, barStyle]} pointerEvents="none">
          <Text variant="headline" numberOfLines={1}>
            {data.title}
          </Text>
        </Animated.View>
        <View style={styles.round} />
      </View>

      <Animated.View entering={FadeIn.delay(200)} style={styles.barWrap}>
        <BlurView intensity={60} tint={dark ? "dark" : "light"} style={[styles.bar, { paddingBottom: insets.bottom + space.md, borderTopColor: colors.hairline }]}>
          <View style={styles.barText}>
            <Text variant="headline" numberOfLines={1}>
              Official notice
            </Text>
            <Text variant="caption" tint="muted" numberOfLines={1}>
              {sourceUrl ? "Opens cpsc.gov" : "Link unavailable"}
            </Text>
          </View>
          {sourceUrl ? (
            <Tap
              onPress={shareNotice}
              haptic="light"
              accessibilityLabel="Share notice"
              style={[styles.share, { borderColor: colors.hairline, backgroundColor: colors.surface }]}
            >
              <Icon name="square.and.arrow.up" size={17} color={colors.ink} />
            </Tap>
          ) : null}
          <Button label="Review notice" icon="safari" size="md" disabled={!sourceUrl} onPress={() => sourceUrl && void WebBrowser.openBrowserAsync(sourceUrl)} />
        </BlurView>
      </Animated.View>
    </View>
  );
}

function Meta({ icon, text }: { icon: string; text: string }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.meta, { backgroundColor: colors.surfaceAlt }]}>
      <Icon name={icon} size={12} color={colors.inkSoft} />
      <Text variant="caption" tint="soft">
        {text}
      </Text>
    </View>
  );
}

function Highlight({ icon, title, body, tone }: { icon: string; title: string; body: string; tone: "matched" | "success" }) {
  const { colors, tones } = useTheme();
  const color = tone === "matched" ? tones.matched.fg : colors.success;
  const bg = tone === "matched" ? tones.matched.bg : colors.successSoft;
  return (
    <Card style={styles.highlight}>
      <View style={[styles.highlightIcon, { backgroundColor: bg }]}>
        <Icon name={icon} size={16} color={color} />
      </View>
      <View style={styles.flex}>
        <Text variant="headline">{title}</Text>
        <Text variant="callout" tint="soft">
          {body}
        </Text>
      </View>
    </Card>
  );
}

function ProductBlock({ product, highlighted }: { product: ProductOut; highlighted: boolean }) {
  const { colors } = useTheme();
  const models = product.identifiers.filter((i) => i.kind === "model");
  const others = product.identifiers.filter((i) => i.kind !== "model");
  return (
    <View style={[styles.product, { backgroundColor: colors.surface, borderColor: highlighted ? colors.ink : colors.hairline, borderWidth: highlighted ? 1.5 : 1 }]}>
      {highlighted ? (
        <Text variant="micro" tint="muted">
          FROM YOUR SEARCH
        </Text>
      ) : null}
      <Text variant="headline">{product.name}</Text>
      {product.brand || product.units ? (
        <Text variant="caption" tint="soft">
          {[product.brand, product.units ? `${product.units} units` : null].filter(Boolean).join(" · ")}
        </Text>
      ) : null}
      {models.length || others.length ? (
        <View style={styles.idChips}>
          {[...models, ...others].slice(0, 12).map((identifier) => (
            <View key={`${identifier.kind}-${identifier.normalized_value}`} style={[styles.idChip, { backgroundColor: colors.surfaceAlt }]}>
              <Text variant="caption" style={styles.mono}>
                {identifier.raw_value}
              </Text>
              {identifier.kind !== "model" ? (
                <Text variant="micro" tint="muted">
                  {identifier.kind.toUpperCase()}
                </Text>
              ) : null}
            </View>
          ))}
        </View>
      ) : (
        <Text variant="caption" tint="muted">
          No identifiers listed.
        </Text>
      )}
      {product.rules.length ? (
        <View style={styles.rules}>
          {product.rules.map((rule) => (
            <View key={rule.id} style={[styles.rule, { borderLeftColor: colors.hairline }]}>
              <Text variant="caption" weight="700">
                {rule.kind.replaceAll("_", " ")} · {rule.required ? "required" : "optional"} · {rule.review_status.replaceAll("_", " ")}
              </Text>
              <Text variant="caption" tint="soft" numberOfLines={3}>
                “{rule.source_excerpt}”
              </Text>
            </View>
          ))}
        </View>
      ) : (
        <Text variant="caption" tint="muted">
          No structured rules — unknown criteria stay unknown.
        </Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  wideContent: { paddingHorizontal: PAGE_PADDING, paddingTop: 32, paddingBottom: 64 },
  widePage: { width: "100%", maxWidth: CONTENT_MAX, alignSelf: "center", gap: space.xl },
  backWide: { alignSelf: "flex-start" },
  wideRow: { flexDirection: "row", gap: space.xxxl + space.md, alignItems: "flex-start" },
  wideSide: { width: GALLERY_WIDTH, gap: space.lg },
  wideMain: { flex: 1, minWidth: 0, gap: space.md },
  galleryWide: { height: 420, borderRadius: radius.xl, overflow: "hidden", padding: space.xxl },
  galleryArrow: { position: "absolute", top: "50%", marginTop: -20, width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  galleryPrev: { left: space.md },
  galleryNext: { right: space.md },
  dotsWide: { position: "absolute", bottom: space.lg, alignSelf: "center", flexDirection: "row", gap: 5 },
  actionsWide: { gap: space.md },
  screen: { flex: 1 },
  flex: { flex: 1 },
  center: { alignItems: "center", justifyContent: "center", gap: space.sm },
  body: { padding: space.xl, gap: space.md },
  dots: { position: "absolute", bottom: 40, alignSelf: "center", flexDirection: "row", gap: 5 },
  dotItem: { height: 6, borderRadius: 3 },
  sheet: {
    marginTop: -28,
    borderTopLeftRadius: radius.xl,
    borderTopRightRadius: radius.xl,
    padding: space.xl,
    paddingTop: space.xxl,
    gap: space.md,
  },
  metaRow: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  meta: { flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.pill },
  highlights: { gap: space.md, marginTop: space.sm },
  highlight: { flexDirection: "row", gap: space.md, alignItems: "flex-start" },
  highlightIcon: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" },
  section: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.xl, marginTop: space.md, gap: space.md },
  more: { flexDirection: "row", alignItems: "center", gap: 6, alignSelf: "flex-start" },
  underline: { textDecorationLine: "underline" },
  product: { borderRadius: radius.md, padding: space.lg, gap: space.sm },
  idChips: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  idChip: { flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 8, paddingVertical: 4, borderRadius: 8 },
  mono: { fontFamily: "Menlo" },
  rules: { gap: space.sm, marginTop: 4 },
  rule: { borderLeftWidth: 3, paddingLeft: space.md, gap: 2 },
  topBar: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingHorizontal: space.lg,
    paddingBottom: 8,
    overflow: "hidden",
  },
  topBarLine: { borderBottomWidth: StyleSheet.hairlineWidth },
  topTitle: { flex: 1, alignItems: "center" },
  round: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  barWrap: { position: "absolute", left: 0, right: 0, bottom: 0 },
  bar: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingHorizontal: space.xl,
    paddingTop: space.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    overflow: "hidden",
  },
  barText: { flex: 1 },
  share: { width: 46, height: 46, borderRadius: 23, borderWidth: 1, alignItems: "center", justifyContent: "center" },
});
