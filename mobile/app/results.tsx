import * as WebBrowser from "expo-web-browser";
import { FlatList, ScrollView, StyleSheet, View, type ViewStyle } from "react-native";
import Animated, { FadeIn, FadeInDown } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { ResultCard } from "@/components/ResultCard";
import { SearchProgress, SearchTrace } from "@/components/SearchPipeline";
import { Banner, EmptyState, ResultSkeleton } from "@/components/Surfaces";
import { Tap } from "@/components/Tap";
import { Text } from "@/components/Text";
import { groupByRecall } from "@/lib/format";
import { CONTENT_MAX, PAGE_PADDING, itemWidth, useLayout } from "@/lib/layout";
import { describeDraft, useSearch } from "@/lib/search";
import { expectedChannels } from "@/lib/trace";
import { radius, space, useTheme } from "@/lib/theme";
import { goBack } from "@/lib/navigation";

const SIDE_PANEL = 380;

const stickyTop = { position: "sticky", top: 24 } as unknown as ViewStyle;

const BRANCH_COPY: Record<string, string> = {
  exact_identifier: "Exact identifier first",
  description_only: "Description search",
  photo_only: "Photo search",
  photo_with_text: "Photo + description",
  receipt_line: "Receipt line",
  fixed_baseline: "Fixed baseline",
};

export default function ResultsScreen() {
  const { colors, shadowSoft } = useTheme();
  const insets = useSafeAreaInsets();
  const { response, loading, error, submitted, run, cancel } = useSearch();
  const { isWide, contentWidth } = useLayout();
  const groups = response ? groupByRecall(response.results) : [];
  const degraded = response?.channels.filter((c) => c.status !== "ok") ?? [];
  const pending = submitted
    ? expectedChannels(
        submitted.mode,
        Boolean(submitted.image),
        Boolean(submitted.refinement.model.trim() || submitted.refinement.upc.trim()),
      )
    : ["dense", "sparse"];

  const summaryBlock = loading ? (
    <Text variant="title">Searching notices…</Text>
  ) : response ? (
    <Animated.View entering={FadeIn} style={styles.summary}>
      <Text variant="title">
        {groups.length ? `${groups.length} notice${groups.length === 1 ? "" : "s"} to review` : "No candidates"}
      </Text>
      <Text variant="caption" tint="muted">
        {BRANCH_COPY[response.planner_branch] ?? response.planner_branch.replaceAll("_", " ")} · {Math.round(response.timings_ms.total ?? 0)} ms ·
        sorted by evidence, then similarity
      </Text>
    </Animated.View>
  ) : null;

  const traceBlock = loading ? (
    <SearchProgress channels={pending} />
  ) : response ? (
    <SearchTrace response={response} notices={groups.length} />
  ) : null;

  const bannersBlock = (
    <>
      {response?.partial ? (
        <Banner tone="verify" icon="exclamationmark.triangle.fill" title="Partial results">
          {`Some channels were unavailable (${degraded.map((c) => `${c.name}: ${c.status}`).join(", ") || "time budget"}). Candidates may be missing.`}
        </Banner>
      ) : null}
      {response?.warnings.includes("no_exact_identifier_match_showing_semantic_candidates") ? (
        <Banner tone="conflict" icon="number">
          No notice lists that exact identifier. These are similar products — similarity is not identity.
        </Banner>
      ) : null}
      {response?.warnings.includes("upc_invalid_used_as_text_only") ? (
        <Banner tone="conflict" icon="barcode.viewfinder">
          That UPC fails the check-digit test, so it was used only as search text.
        </Banner>
      ) : null}
      {response?.warnings.includes("only_relaxed_identifier_matches") ? (
        <Banner tone="verify" icon="number" title="Check how the model is printed">
          A notice lists a model that matches yours only when spaces or dashes are ignored. Near-identical models are not
          treated as the same product — retype the model exactly as it appears on the label.
        </Banner>
      ) : null}
    </>
  );

  const header = (
    <View style={styles.listHeader}>
      {summaryBlock}
      {traceBlock}
      {bannersBlock}
    </View>
  );

  const topBar = (
    <View style={[styles.topBar, isWide ? styles.topBarWide : { paddingTop: insets.top + space.sm }, { backgroundColor: colors.bg }]}>
      <Tap onPress={() => goBack()} haptic="selection" accessibilityLabel="Back" style={[styles.round, shadowSoft, { backgroundColor: colors.surface }]}>
        <Icon name="chevron.left" size={16} color={colors.ink} weight="bold" />
      </Tap>
      <Tap
        onPress={() => goBack()}
        haptic="selection"
        scaleTo={0.98}
        accessibilityLabel="Edit search"
        style={[styles.queryPill, shadowSoft, { backgroundColor: colors.surface }]}
      >
        <Icon name="magnifyingglass" size={15} color={colors.ink} weight="semibold" />
        <Text variant="headline" numberOfLines={1} style={styles.flex}>
          {submitted ? describeDraft(submitted) : "Search"}
        </Text>
      </Tap>
    </View>
  );

  const errorBlock = error ? (
    <EmptyState icon="wifi.exclamationmark" title="Search didn't finish" body={error}>
      <Button label="Try again" onPress={() => void run()} />
    </EmptyState>
  ) : null;

  const emptyBlock = loading ? (
    <View style={styles.skeletons}>
      <ResultSkeleton />
      <Button label="Cancel" variant="ghost" size="md" onPress={() => { cancel(); goBack(); }} />
    </View>
  ) : response ? (
    <EmptyState
      icon="magnifyingglass"
      title="Nothing in the indexed snapshot"
      body="This does not mean the product is safe or unrecalled. Try other words, add the model number, or check cpsc.gov directly."
    >
      <Button label="Refine search" onPress={() => goBack()} />
      <Button label="Open cpsc.gov/Recalls" variant="ghost" icon="safari" onPress={() => void WebBrowser.openBrowserAsync("https://www.cpsc.gov/Recalls")} />
    </EmptyState>
  ) : null;

  const footerBlock = groups.length && !loading ? (
    <Animated.View entering={FadeInDown.delay(200)} style={[styles.footer, { borderColor: colors.hairline }]}>
      <Icon name="info.circle" size={15} color={colors.inkMuted} />
      <Text variant="caption" tint="muted" style={styles.flex}>
        Ranks and scores are retrieval evidence, not the probability of a recall. Review the official notice before acting.
      </Text>
    </Animated.View>
  ) : null;

  if (isWide) {
    const mainWidth = contentWidth - SIDE_PANEL - space.xxl;
    const tile = itemWidth(mainWidth, 2, space.xl);
    return (
      <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.wideContent}>
        <View style={styles.widePage}>
          {topBar}
          <View style={styles.wideRow}>
            <View style={[styles.wideMain, { width: mainWidth }]}>
              {summaryBlock}
              {bannersBlock}
              {errorBlock ?? (loading || !groups.length ? emptyBlock : (
                <View style={styles.grid}>
                  {groups.map((group, index) => (
                    <View key={group.recallId} style={{ width: tile }}>
                      <ResultCard results={group.items} index={index} />
                    </View>
                  ))}
                </View>
              ))}
              {footerBlock}
            </View>
            <View style={[styles.wideSide, stickyTop]}>{traceBlock}</View>
          </View>
        </View>
      </ScrollView>
    );
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.bg }]}>
      {topBar}
      {errorBlock ? (
        <View style={styles.center}>{errorBlock}</View>
      ) : (
        <FlatList
          data={loading ? [] : groups}
          keyExtractor={(group) => group.recallId}
          ListHeaderComponent={header}
          contentContainerStyle={[styles.list, { paddingBottom: insets.bottom + space.xxxl }]}
          ItemSeparatorComponent={() => <View style={{ height: space.xl }} />}
          renderItem={({ item, index }) => <ResultCard results={item.items} index={index} />}
          ListEmptyComponent={emptyBlock ?? undefined}
          ListFooterComponent={footerBlock ?? undefined}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  topBar: { flexDirection: "row", alignItems: "center", gap: space.md, paddingHorizontal: space.xl, paddingBottom: space.md, zIndex: 2 },
  round: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  queryPill: {
    flex: 1,
    height: 48,
    borderRadius: radius.pill,
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
    paddingHorizontal: space.lg,
  },
  list: { paddingHorizontal: space.xl, paddingTop: space.sm },
  listHeader: { gap: space.md, marginBottom: space.xl },
  summary: { gap: 4 },
  skeletons: { gap: space.xl },
  center: { flex: 1, justifyContent: "center" },
  footer: { flexDirection: "row", gap: space.sm, marginTop: space.xxl, paddingTop: space.lg, borderTopWidth: StyleSheet.hairlineWidth },
  flex: { flex: 1 },
  topBarWide: { paddingHorizontal: 0, paddingTop: 0, paddingBottom: space.xl, maxWidth: 760 },
  wideContent: { paddingHorizontal: PAGE_PADDING, paddingTop: 32, paddingBottom: 64 },
  widePage: { width: "100%", maxWidth: CONTENT_MAX, alignSelf: "center" },
  wideRow: { flexDirection: "row", gap: space.xxl, alignItems: "flex-start" },
  wideMain: { gap: space.lg },
  wideSide: { width: SIDE_PANEL, gap: space.lg },
  grid: { flexDirection: "row", flexWrap: "wrap", gap: space.xl, marginTop: space.sm },
});
