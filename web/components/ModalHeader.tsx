import { StyleSheet, View } from "react-native";
import { goBack } from "@/lib/navigation";
import { space, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { Clickable } from "./Clickable";
import { Text } from "./Text";

export function ModalHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  const { colors } = useTheme();
  return (
    <View style={styles.header}>
      <View style={styles.flex}>
        <Text variant="title">{title}</Text>
        {subtitle ? (
          <Text variant="callout" tint="soft">
            {subtitle}
          </Text>
        ) : null}
      </View>
      <Clickable onPress={() => goBack()} accessibilityLabel="Close" style={[styles.close, { backgroundColor: colors.surfaceAlt }]}>
        <Icon name="close" size={14} color={colors.ink} />
      </Clickable>
    </View>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: "row", alignItems: "flex-start", gap: space.md, marginBottom: space.lg },
  flex: { flex: 1, gap: 4 },
  close: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" },
});
