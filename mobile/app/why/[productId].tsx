import { router, useLocalSearchParams } from "expo-router";
import { ScrollView, StyleSheet, View } from "react-native";
import { ModalFrame } from "@/components/ModalFrame";
import { Button } from "@/components/Button";
import { EvidenceList } from "@/components/EvidenceList";
import { Icon } from "@/components/Icon";
import { StatusPill } from "@/components/StatusPill";
import { EmptyState } from "@/components/Surfaces";
import { Text } from "@/components/Text";
import { channelLabel, channelSymbol, statusCopy } from "@/lib/format";
import { useSearch } from "@/lib/search";
import { radius, space, useTheme } from "@/lib/theme";

export default function WhySheet() {
  const { productId } = useLocalSearchParams<{ productId: string }>();
  const { colors } = useTheme();
  const { response } = useSearch();
  const result = response?.results.find((r) => r.product_id === productId);

  if (!result) {
    return (
      <ModalFrame height={420}>
        <EmptyState icon="questionmark.circle" title="Result no longer available" body="Run the search again to see its evidence." />
      </ModalFrame>
    );
  }
  const copy = statusCopy(result.match_status);
  const channels = Object.entries(result.channel_ranks);

  return (
    <ModalFrame height={820}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={styles.head}>
          <StatusPill status={result.match_status} />
          <Text variant="title">{result.title}</Text>
          <Text variant="callout" tint="soft">
            {copy.detail}
          </Text>
        </View>

        <View style={styles.block}>
          <Text variant="heading">How it was found</Text>
          <View style={styles.channels}>
            {result.exact_match ? (
              <View style={[styles.channel, { backgroundColor: colors.primary }]}>
                <Icon name="number" size={15} color={colors.onPrimary} weight="bold" />
                <Text variant="caption" weight="700" color={colors.onPrimary}>
                  {result.exact_match === "strict" ? "Exact identifier" : "Identifier, separators ignored"}
                </Text>
              </View>
            ) : null}
            {channels.map(([channel, rank]) => (
              <View key={channel} style={[styles.channel, { backgroundColor: colors.surface, borderColor: colors.hairline, borderWidth: 1 }]}>
                <Icon name={channelSymbol(channel)} size={15} color={colors.ink} />
                <Text variant="caption" weight="600">
                  {channelLabel(channel)}
                </Text>
                <View style={[styles.rank, { backgroundColor: colors.surfaceAlt }]}>
                  <Text variant="micro">#{rank}</Text>
                </View>
              </View>
            ))}
          </View>
          <Text variant="caption" tint="muted">
            Fusion score {result.fusion_score.toFixed(4)} · candidate strength {result.candidate_strength.replaceAll("_", " ")}
          </Text>
        </View>

        {result.exact_evidence.length ? (
          <View style={styles.block}>
            <Text variant="heading">Identifier evidence</Text>
            {result.exact_evidence.map((item, index) => (
              <View key={index} style={[styles.idRow, { backgroundColor: colors.surface, borderColor: colors.hairline }]}>
                <Text variant="headline" style={styles.mono}>
                  {item.raw_value}
                </Text>
                <Text variant="caption" tint="soft">
                  {item.kind} · {item.provenance.replaceAll("_", " ")} · {item.trust}
                </Text>
                {item.evidence_text ? (
                  <Text variant="caption" tint="muted" numberOfLines={3}>
                    “{item.evidence_text}”
                  </Text>
                ) : null}
              </View>
            ))}
          </View>
        ) : null}

        <View style={styles.block}>
          <Text variant="heading">Applicability criteria</Text>
          <EvidenceList evidence={result.evidence} />
        </View>

        <Button
          label="Add details to check"
          variant="secondary"
          icon="slider.horizontal.3"
          onPress={() => {
            router.dismissAll();
          }}
        />
        <Text variant="caption" tint="muted" align="center">
          Ranks are retrieval evidence, not probabilities of a recall.
        </Text>
      </ScrollView>
    </ModalFrame>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.xxl, paddingTop: space.xxxl, gap: space.xxl, paddingBottom: 60 },
  head: { gap: space.sm },
  block: { gap: space.md },
  channels: { flexDirection: "row", flexWrap: "wrap", gap: space.sm },
  channel: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.md, paddingVertical: 8, borderRadius: radius.pill },
  rank: { paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.pill },
  idRow: { borderWidth: 1, borderRadius: radius.md, padding: space.md, gap: 4 },
  mono: { fontFamily: "Menlo" },
});
