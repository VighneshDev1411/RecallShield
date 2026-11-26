import { SymbolView, type SymbolViewProps } from "expo-symbols";
import { Platform, Text, View } from "react-native";

type Props = {
  name: string;
  size?: number;
  color: string;
  weight?: "regular" | "medium" | "semibold" | "bold";
};

const WEB_FALLBACK: Record<string, string> = {
  magnifyingglass: "⌕",
  "camera.fill": "◉",
  camera: "◉",
  "photo.on.rectangle": "▣",
  photo: "▣",
  number: "#",
  "barcode.viewfinder": "▥",
  "doc.text": "≡",
  "text.alignleft": "≡",
  "chevron.right": "›",
  "chevron.left": "‹",
  "chevron.down": "⌄",
  "xmark": "✕",
  "xmark.circle.fill": "✕",
  "plus": "+",
  "bell.fill": "●",
  "shippingbox.fill": "▦",
  "person.crop.circle.fill": "◍",
  "exclamationmark.triangle.fill": "!",
  "questionmark.circle.fill": "?",
  "questionmark.circle": "?",
  "notequal.circle.fill": "≠",
  "circle.dotted": "·",
  "checkmark.circle.fill": "✓",
  "checkmark": "✓",
  "xmark.circle.fill.alt": "✕",
  sparkles: "✦",
  textformat: "T",
  "arrow.up.right": "↗",
  "safari": "↗",
  "slider.horizontal.3": "≡",
  "clock.arrow.circlepath": "↺",
  "trash": "⌫",
  "shield.lefthalf.filled": "◐",
  "server.rack": "▤",
  "chart.bar.xaxis": "▮",
  "info.circle": "i",
  "lock.fill": "●",
  "wifi.exclamationmark": "!",
  "bolt.fill": "ϟ",
  "receipt": "▤",
  "tag.fill": "◆",
  "calendar": "▦",
};

export function Icon({ name, size = 20, color, weight = "medium" }: Props) {
  if (Platform.OS !== "ios") {
    return (
      <View style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}>
        <Text style={{ color, fontSize: size * 0.85, lineHeight: size, fontWeight: "700" }}>{WEB_FALLBACK[name] ?? "•"}</Text>
      </View>
    );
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
