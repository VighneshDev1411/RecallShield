import Ionicons from "@expo/vector-icons/Ionicons";
import { SymbolView, type SymbolViewProps } from "expo-symbols";
import type { ComponentProps } from "react";
import { Platform } from "react-native";
import { webIconName } from "@/lib/webIcons";

type Props = {
  name: string;
  size?: number;
  color: string;
  weight?: "regular" | "medium" | "semibold" | "bold";
};

type IoniconName = ComponentProps<typeof Ionicons>["name"];

export function Icon({ name, size = 20, color, weight = "medium" }: Props) {
  if (Platform.OS !== "ios") {
    return <Ionicons name={webIconName(name) as IoniconName} size={size} color={color} accessibilityElementsHidden importantForAccessibility="no" />;
  }
  return (
    <SymbolView
      name={name as SymbolViewProps["name"]}
      size={size}
      tintColor={color}
      weight={weight}
      style={{ width: size, height: size }}
      resizeMode="scaleAspectFit"
    />
  );
}
