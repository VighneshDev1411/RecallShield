import { Text as RNText, type TextProps, type TextStyle } from "react-native";
import { type TypeVariant, type as typography, useTheme } from "@/lib/theme";

type Tint = "ink" | "soft" | "muted" | "inverse" | "accent";

export type AppTextProps = TextProps & {
  variant?: TypeVariant;
  tint?: Tint;
  color?: string;
  weight?: TextStyle["fontWeight"];
  align?: TextStyle["textAlign"];
};

export function Text({ variant = "body", tint = "ink", color, weight, align, style, ...rest }: AppTextProps) {
  const { colors } = useTheme();
  const tints: Record<Tint, string> = {
    ink: colors.ink,
    soft: colors.inkSoft,
    muted: colors.inkMuted,
    inverse: colors.onPrimary,
    accent: colors.accent,
  };
  return (
    <RNText
      {...rest}
      style={[
        typography[variant] as TextStyle,
        { color: color ?? tints[tint] },
        weight ? { fontWeight: weight } : null,
        align ? { textAlign: align } : null,
        style,
      ]}
    />
  );
}
