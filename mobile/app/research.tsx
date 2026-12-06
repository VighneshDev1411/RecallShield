import { RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import Animated, { FadeInDown } from "react-native-reanimated";
import { BarRow } from "@/components/AnimatedBar";
import { Icon } from "@/components/Icon";
import { Banner, Card, EmptyState, Skeleton } from "@/components/Surfaces";
import { Text } from "@/components/Text";
import { apiRequest } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import type { RunSummary } from "@/lib/types";
import { useCountUp } from "@/lib/useCountUp";
import { WIDE_PAGE, itemWidth, useLayout } from "@/lib/layout";
import { useResource } from "@/lib/useResource";

type Strategy = { id: string; label: string; subset: string; metrics: Record<string, number | null>; latency_ms?: { p95: number } };
type Sweep = { sweep: string; value: number; ann_recall_at_10: number; p95_ms?: number; actual_selectivity?: number };
type ReverseRow = { inventory_size: number; mode: string; budget: number; coverage: number | null; false_alerts: number };
type Forward = { inventory_size: number; extrapolated_full_inventory_s: number };
type Verification = { p2: { false_decisive: number; decisive_outputs: number }; naive_identifier_rule: { false_decisive: number; decisive_outputs: number } };

type Research = {
  retrieval: { run: RunSummary; strategies: Strategy[]; verification: Verification | null; queries: number } | null;
  ann: { run: RunSummary; sweeps: Sweep[]; points: number } | null;
  reverse: { run: RunSummary; rows: ReverseRow[]; forward: Forward[] } | null;
};

type RunDetail = { aggregate: Record<string, unknown> | null };

async function loadResearch(): Promise<Research> {
  const { runs } = await apiRequest<{ runs: RunSummary[] }>("/api/v1/research/runs");
  const latest = (type: string) => runs.find((run) => run.run_type === type && run.status === "completed");
  const detail = async (run: RunSummary | undefined) =>
    run ? ((await apiRequest<RunDetail>(`/api/v1/research/runs/${run.run_id}`)).aggregate ?? null) : null;
  const [retrievalRun, annRun, reverseRun] = [latest("retrieval"), latest("ann"), latest("reverse")];
  const [retrieval, ann, reverse] = await Promise.all([detail(retrievalRun), detail(annRun), detail(reverseRun)]);
  return {
    retrieval:
      retrievalRun && retrieval
        ? {
            run: retrievalRun,
            strategies: ((retrieval.strategies as Strategy[]) ?? []).filter((s) => s.subset === "all_queries"),
            verification: (retrieval.verification as Verification) ?? null,
            queries: Number((retrieval.headline as { queries?: number })?.queries ?? 0),
          }
        : null,
    ann: annRun && ann ? { run: annRun, sweeps: (ann.sweeps as Sweep[]) ?? [], points: Number((ann.headline as { points?: number })?.points ?? 0) } : null,
    reverse:
      reverseRun && reverse
        ? { run: reverseRun, rows: (reverse.reverse as ReverseRow[]) ?? [], forward: (reverse.forward_comparison as Forward[]) ?? [] }
        : null,
  };
}

export default function ResearchScreen() {
  const { colors } = useTheme();
  const { isWide, isWeb, contentWidth } = useLayout();
  const cell = isWide ? itemWidth(contentWidth, 2, space.xl) : undefined;
  const research = useResource(loadResearch, []);
  const data = research.data;

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={isWide ? [WIDE_PAGE, styles.wideGap] : styles.content}
      refreshControl={<RefreshControl refreshing={research.refreshing} onRefresh={() => void research.refresh()} tintColor={colors.inkMuted} />}
    >
      {isWeb ? <Text variant="display">Research</Text> : null}
      <Text variant="callout" tint="soft">
        Measured on the real CPSC corpus. Labels are pending manual review, so relative comparisons matter more than absolute scores.
      </Text>
      {research.error ? <Banner tone="matched" action={{ label: "Retry", onPress: () => void research.reload() }}>{research.error}</Banner> : null}
      {research.loading ? (
        <View style={styles.gap}>
          <Skeleton height={260} rounded={radius.lg} />
          <Skeleton height={200} rounded={radius.lg} />
        </View>
      ) : data && (data.retrieval || data.ann || data.reverse) ? (
        <View style={isWide ? styles.columns : styles.gap}>
          <View style={[styles.gap, cell ? { width: cell } : undefined]}>
            {data.retrieval ? <RetrievalCard data={data.retrieval} /> : null}
            {isWide && data.ann ? <AnnCard data={data.ann} /> : null}
          </View>
          <View style={[styles.gap, cell ? { width: cell } : undefined]}>
            {data.retrieval?.verification ? <VerificationCard verification={data.retrieval.verification} /> : null}
            {data.reverse ? <ReverseCard data={data.reverse} /> : null}
            {!isWide && data.ann ? <AnnCard data={data.ann} /> : null}
          </View>
        </View>
      ) : research.error ? null : (
        <EmptyState icon="chart.bar.xaxis" title="No completed runs" body="Run make benchmark, benchmark-index and benchmark-reverse to produce measured results." />
      )}
    </ScrollView>
  );
}

function Section({ icon, title, subtitle, run, index, children }: { icon: string; title: string; subtitle: string; run: RunSummary; index: number; children: React.ReactNode }) {
  const { colors } = useTheme();
  return (
    <Animated.View entering={FadeInDown.delay(index * 90).springify().damping(18)}>
      <Card style={styles.card}>
        <View style={styles.head}>
          <View style={[styles.icon, { backgroundColor: colors.surfaceAlt }]}>
            <Icon name={icon} size={17} color={colors.ink} />
          </View>
          <View style={styles.flex}>
            <Text variant="headline">{title}</Text>
            <Text variant="caption" tint="muted">
              {subtitle}
            </Text>
          </View>
        </View>
        {children}
        <Text variant="caption" tint="muted" style={styles.runId}>
          {run.run_id} · {formatDate(run.created_at)}
        </Text>
      </Card>
    </Animated.View>
  );
}

function RetrievalCard({ data }: { data: NonNullable<Research["retrieval"]> }) {
  const order = ["B0", "B1", "B2", "B3", "B4", "B5", "P1", "P2"];
  const rows = order.map((id) => data.strategies.find((s) => s.id === id)).filter((s): s is Strategy => Boolean(s));
  return (
    <Section index={0} icon="magnifyingglass" title="Finding the right notice" subtitle={`Recall@10 on ${data.queries} held-out test queries`} run={data.run}>
      {rows.map((row, i) => {
        const value = row.metrics["recall@10"] ?? 0;
        return <BarRow key={row.id} label={`${row.id} ${METHOD_NAMES[row.id] ?? row.label}`} fraction={value} display={value.toFixed(3)} highlight={row.id === "P2"} delay={150 + i * 70} />;
      })}
      <Text variant="caption" tint="soft">
        P2 is RecallShield: adaptive multi-channel search with verification. Text-only fusion (B4) cannot answer photo queries.
      </Text>
    </Section>
  );
}

const METHOD_NAMES: Record<string, string> = {
  B0: "exact ID",
  B1: "keywords",
  B2: "semantic",
  B3: "image",
  B4: "text RRF",
  B5: "multi RRF",
  P1: "adaptive",
  P2: "ours",
};

function VerificationCard({ verification }: { verification: Verification }) {
  const { colors, tones, shadow } = useTheme();
  const ours = useCountUp(verification.p2.false_decisive, 900);
  const naive = useCountUp(verification.naive_identifier_rule.false_decisive, 900);
  return (
    <Animated.View entering={FadeInDown.delay(90).springify().damping(18)} style={styles.tiles}>
      <View style={[styles.tile, shadow, { backgroundColor: colors.surface }]}>
        <Text variant="micro" tint="muted">
          RECALLSHIELD
        </Text>
        <Text variant="display" color={colors.success}>
          {ours}/{verification.p2.decisive_outputs}
        </Text>
        <Text variant="caption" tint="soft">
          confident calls that were wrong
        </Text>
      </View>
      <View style={[styles.tile, shadow, { backgroundColor: colors.surface }]}>
        <Text variant="micro" tint="muted">
          NAIVE MODEL RULE
        </Text>
        <Text variant="display" color={tones.matched.fg}>
          {naive}/{verification.naive_identifier_rule.decisive_outputs}
        </Text>
        <Text variant="caption" tint="soft">
          confident calls that were wrong
        </Text>
      </View>
    </Animated.View>
  );
}

function AnnCard({ data }: { data: NonNullable<Research["ann"]> }) {
  const m = data.sweeps.filter((s) => s.sweep === "hnsw_m");
  const filters = data.sweeps.filter((s) => s.sweep === "filter");
  return (
    <Section index={2} icon="chart.bar.xaxis" title="Vector index quality" subtitle={`HNSW fidelity to exact search · ${data.points.toLocaleString("en-US")} vectors`} run={data.run}>
      <Text variant="micro" tint="muted">
        GRAPH DEGREE (m)
      </Text>
      {m.map((row, i) => (
        <BarRow key={`m${row.value}`} label={`m = ${row.value}`} fraction={row.ann_recall_at_10} display={row.ann_recall_at_10.toFixed(3)} highlight={row.value === 16} delay={150 + i * 80} />
      ))}
      <Text variant="micro" tint="muted">
        FILTERED SEARCH (share of points kept)
      </Text>
      {filters.map((row, i) => (
        <BarRow
          key={`f${row.value}`}
          label={`${Math.round(row.value * 100)}% kept`}
          fraction={row.ann_recall_at_10}
          display={row.ann_recall_at_10.toFixed(3)}
          muted={row.ann_recall_at_10 < 0.9}
          delay={400 + i * 80}
        />
      ))}
      <Text variant="caption" tint="soft">
        m = 16 is the production setting. Broad filters are the weak spot: fidelity drops to {filters.at(-1)?.ann_recall_at_10.toFixed(2) ?? "—"} at 50%.
      </Text>
    </Section>
  );
}

function ReverseCard({ data }: { data: NonNullable<Research["reverse"]> }) {
  const rows = data.rows.filter((r) => r.mode === "ann" && r.inventory_size === Math.max(...data.rows.map((x) => x.inventory_size)));
  const forward = data.forward.find((f) => f.inventory_size === rows[0]?.inventory_size);
  const falseAlerts = data.rows.reduce((sum, r) => sum + r.false_alerts, 0);
  return (
    <Section
      index={3}
      icon="bell.fill"
      title="Matching new recalls to your items"
      subtitle={`${rows[0]?.inventory_size.toLocaleString("en-US") ?? "—"} synthetic items · 30 held-out notices`}
      run={data.run}
    >
      <Text variant="micro" tint="muted">
        AFFECTED ITEMS FOUND, BY CANDIDATE BUDGET
      </Text>
      {rows.map((row, i) => (
        <BarRow key={row.budget} label={`budget ${row.budget}`} fraction={row.coverage ?? 0} display={(row.coverage ?? 0).toFixed(3)} highlight={row.budget === rows.at(-1)?.budget} delay={150 + i * 80} />
      ))}
      <Text variant="caption" tint="soft">
        {falseAlerts} false alerts across every run.
        {forward ? ` Checking each item one by one would take about ${Math.round(forward.extrapolated_full_inventory_s)} s; reverse matching checks a notice in milliseconds.` : ""}
      </Text>
    </Section>
  );
}

const styles = StyleSheet.create({
  columns: { flexDirection: "row", gap: space.xl, alignItems: "flex-start" },
  wideGap: { gap: space.lg },
  content: { padding: space.xl, gap: space.lg, paddingBottom: 80 },
  gap: { gap: space.lg },
  card: { gap: space.md },
  head: { flexDirection: "row", alignItems: "center", gap: space.md, marginBottom: space.xs },
  icon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1, gap: 2 },
  runId: { fontFamily: "Menlo", fontSize: 11 },
  tiles: { flexDirection: "row", gap: space.md },
  tile: { flex: 1, borderRadius: radius.lg, padding: space.lg, gap: 4 },
});
