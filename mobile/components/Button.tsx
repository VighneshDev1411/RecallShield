import { ActivityIndicator, StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import { radius, space, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";
import { Tap } from "./Tap";
import { Text } from "./Text";

type Variant = "primary" | "secondary" | "ghost" | "danger";

type Props = {
  label: string;
  onPress: () => void;
  variant?: Variant;
  icon?: string;
  loading?: boolean;
  disabled?: boolean;
  size?: "lg" | "md" | "sm";
  style?: StyleProp<ViewStyle>;
  accessibilityHint?: string;
  testID?: string;
};

export function Button({ label, onPress, variant = "primary", icon, loading, disabled, size = "lg", style, accessibilityHint, testID }: Props) {
  const { colors } = useTheme();
  const palette: Record<Variant, { bg: string; fg: string; border: string }> = {
    primary: { bg: colors.primary, fg: colors.onPrimary, border: colors.primary },
    secondary: { bg: colors.surfaceAlt, fg: colors.ink, border: colors.surfaceAlt },
    ghost: { bg: "transparent", fg: colors.ink, border: colors.hairline },
    danger: { bg: colors.accentSoft, fg: colors.accent, border: colors.accentSoft },
  };
  const tone = palette[variant];
  const height = size === "lg" ? 56 : size === "md" ? 46 : 36;
  return (
    <Tap
      testID={testID}
      onPress={onPress}
      disabled={disabled || loading}
      haptic={variant === "primary" ? "medium" : "light"}
      accessibilityLabel={label}
      accessibilityHint={accessibilityHint}
      style={[
        styles.base,
        {
          height,
          backgroundColor: tone.bg,
          borderColor: tone.border,
          paddingHorizontal: size === "sm" ? space.md : space.xl,
        },
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={tone.fg} />
      ) : (
        <View style={styles.row}>
          {icon ? <Icon name={icon} size={size === "sm" ? 15 : 18} color={tone.fg} weight="semibold" /> : null}
          <Text variant={size === "sm" ? "caption" : "headline"} color={tone.fg} weight="600">
            {label}
          </Text>
        </View>
      )}
    </Tap>
  );
}

const styles = StyleSheet.create({
  base: {
    borderRadius: radius.pill,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: StyleSheet.hairlineWidth,
  },
  row: { flexDirection: "row", alignItems: "center", gap: space.sm },
});
