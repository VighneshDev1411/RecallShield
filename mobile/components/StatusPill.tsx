import { StyleSheet, View } from "react-native";
import { statusCopy } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { Text } from "./Text";

export function StatusPill({ status, floating = false }: { status: string; floating?: boolean }) {
  const { tones, colors, shadowSoft } = useTheme();
  const copy = statusCopy(status);
  const tone = tones[copy.tone];
  return (
    <View
      accessibilityRole="text"
      accessibilityLabel={copy.label}
      style={[
        styles.pill,
        { backgroundColor: floating ? colors.surface : tone.bg, borderColor: floating ? colors.surface : tone.border },
        floating ? shadowSoft : null,
      ]}
    >
      <Icon name={copy.symbol} size={13} color={tone.fg} weight="semibold" />
      <Text variant="caption" color={tone.fg} weight="700">
        {copy.short}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  pill: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    gap: 5,
    paddingHorizontal: space.md - 2,
    paddingVertical: 6,
    borderRadius: radius.pill,
    borderWidth: StyleSheet.hairlineWidth,
  },
});
