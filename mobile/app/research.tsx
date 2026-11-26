import { RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import Animated, { FadeInDown } from "react-native-reanimated";
import { Icon } from "@/components/Icon";
import { Banner, Card, EmptyState, Skeleton } from "@/components/Surfaces";
import { Text } from "@/components/Text";
import { apiRequest } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import type { RunSummary } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const TYPE_COPY: Record<string, { title: string; icon: string; blurb: string }> = {
  retrieval: { title: "Retrieval quality", icon: "magnifyingglass", blurb: "Held-out test split, methods B0–B5, P1, P2" },
  ann: { title: "Vector index", icon: "chart.bar.xaxis", blurb: "HNSW fidelity, filters and INT8 quantization" },
  reverse: { title: "Reverse matching", icon: "bell.fill", blurb: "New notices against synthetic inventories" },
};

function label(key: string): string {
  return key.replaceAll("_", " ").replace(/@/g, " @");
}

function value(raw: unknown): string {
  if (typeof raw === "number") return Number.isInteger(raw) ? raw.toLocaleString("en-US") : raw.toFixed(3);
  if (raw === null || raw === undefined) return "—";
  return String(raw);
}

export default function ResearchScreen() {
  const { colors } = useTheme();
  const runs = useResource(() => apiRequest<{ runs: RunSummary[] }>("/api/v1/research/runs"), []);
  const latest = Object.keys(TYPE_COPY)
    .map((type) => runs.data?.runs.find((run) => run.run_type === type && run.status === "completed"))
    .filter((run): run is RunSummary => Boolean(run));

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={runs.refreshing} onRefresh={() => void runs.refresh()} tintColor={colors.inkMuted} />}
    >
      <Text variant="callout" tint="soft">
        Measured on one laptop with labels pending manual review. Relative comparisons matter more than absolute scores.
      </Text>
      {runs.error ? <Banner tone="matched" action={{ label: "Retry", onPress: () => void runs.reload() }}>{runs.error}</Banner> : null}
      {runs.loading ? (
        <View style={styles.gap}>
          <Skeleton height={150} rounded={radius.lg} />
          <Skeleton height={150} rounded={radius.lg} />
        </View>
      ) : latest.length ? (
        latest.map((run, index) => {
          const copy = TYPE_COPY[run.run_type]!;
          const entries = Object.entries(run.headline ?? {});
          return (
            <Animated.View key={run.run_id} entering={FadeInDown.delay(index * 70).springify().damping(18)}>
              <Card style={styles.card}>
                <View style={styles.head}>
                  <View style={[styles.icon, { backgroundColor: colors.surfaceAlt }]}>
                    <Icon name={copy.icon} size={18} color={colors.ink} />
                  </View>
                  <View style={styles.flex}>
                    <Text variant="headline">{copy.title}</Text>
                    <Text variant="caption" tint="muted">
                      {copy.blurb}
                    </Text>
                  </View>
                </View>
                <View style={styles.metrics}>
                  {entries.map(([key, raw]) => (
                    <View key={key} style={[styles.metric, { backgroundColor: colors.surfaceAlt }]}>
                      <Text variant="heading">{value(raw)}</Text>
                      <Text variant="micro" tint="muted" numberOfLines={2}>
                        {label(key).toUpperCase()}
                      </Text>
                    </View>
                  ))}
                </View>
                <Text variant="caption" tint="muted" style={styles.mono}>
                  {run.run_id} · {formatDate(run.created_at)}
                </Text>
              </Card>
            </Animated.View>
          );
        })
      ) : runs.error ? null : (
        <EmptyState icon="chart.bar.xaxis" title="No completed runs" body="Run make benchmark, benchmark-index and benchmark-reverse to produce measured results." />
      )}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.xl, gap: space.lg, paddingBottom: 80 },
  gap: { gap: space.lg },
  card: { gap: space.lg },
  head: { flexDirection: "row", alignItems: "center", gap: space.md },
  icon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1, gap: 2 },
  metrics: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  metric: { flexBasis: "47%", flexGrow: 1, padding: space.md, borderRadius: radius.md, gap: 4 },
  mono: { fontFamily: "Menlo", fontSize: 11 },
});
