import * as WebBrowser from "expo-web-browser";
import { StyleSheet, View } from "react-native";
import { fieldLabel, outcomeCopy } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import type { EvidenceItem } from "@/lib/types";
import { Icon } from "./Icon";
import { Tap } from "./Tap";
import { Text } from "./Text";

export function EvidenceList({ evidence }: { evidence: EvidenceItem[] }) {
  const { colors, tones } = useTheme();
  if (!evidence.length) {
    return (
      <Text variant="callout" tint="soft">
        No structured criteria for this product. Unknown criteria stay unknown — check the official notice.
      </Text>
    );
  }
  return (
    <View style={styles.list}>
      {evidence.map((item, index) => {
        const outcome = outcomeCopy(item.outcome);
        const tone = tones[outcome.tone];
        return (
          <View key={`${item.rule_id ?? item.field}-${index}`} style={[styles.item, { borderColor: colors.hairline }]}>
            <View style={styles.head}>
              <View style={[styles.badge, { backgroundColor: tone.bg }]}>
                <Icon name={outcome.symbol} size={13} color={tone.fg} weight="semibold" />
                <Text variant="micro" color={tone.fg}>
                  {outcome.label.toUpperCase()}
                </Text>
              </View>
              <Text variant="headline" style={styles.field}>
                {fieldLabel(item.field)}
              </Text>
            </View>
            <Text variant="callout" tint="soft">
              {item.reason}
            </Text>
            {item.user_value || item.source_criterion ? (
              <View style={styles.pair}>
                {item.user_value ? (
                  <Text variant="caption" tint="muted">
                    You: <Text variant="caption" style={styles.mono}>{item.user_value}</Text>
                  </Text>
                ) : null}
                {item.source_criterion ? (
                  <Text variant="caption" tint="muted">
                    Notice: <Text variant="caption" style={styles.mono}>{item.source_criterion}</Text>
                  </Text>
                ) : null}
              </View>
            ) : null}
            {item.source_excerpt ? (
              <View style={[styles.quote, { borderLeftColor: colors.hairline }]}>
                <Text variant="caption" tint="soft">
                  “{item.source_excerpt}”
                </Text>
              </View>
            ) : null}
            {item.action_url ? (
              <Tap onPress={() => void WebBrowser.openBrowserAsync(item.action_url!)} haptic="light" style={styles.link}>
                <Text variant="caption" weight="700" style={styles.underline}>
                  Manufacturer check
                </Text>
                <Icon name="arrow.up.right" size={11} color={colors.ink} weight="bold" />
              </Tap>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { gap: space.sm },
  item: { borderWidth: 1, borderRadius: radius.md, padding: space.md, gap: 6 },
  head: { flexDirection: "row", alignItems: "center", gap: space.sm },
  badge: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radius.pill },
  field: { flex: 1 },
  pair: { gap: 2 },
  mono: { fontFamily: "Menlo" },
  quote: { borderLeftWidth: 3, paddingLeft: space.md },
  link: { flexDirection: "row", alignItems: "center", gap: 4, alignSelf: "flex-start" },
  underline: { textDecorationLine: "underline" },
});
