import { useEffect, type ReactNode } from "react";
import { Pressable, StyleSheet, View, useWindowDimensions } from "react-native";
import { goBack } from "@/lib/navigation";
import { radius, space, useTheme } from "@/lib/theme";
import { Icon } from "./Icon";

export type ModalFrameProps = { children: ReactNode; height?: number; width?: number; showClose?: boolean };

export function ModalFrame({ children, height = 820, width = 600, showClose = true }: ModalFrameProps) {
  const { colors, shadow } = useTheme();
  const window = useWindowDimensions();
  const frameHeight = Math.min(height, window.height - 2 * space.xxl);
  const frameWidth = Math.min(width, window.width - 2 * space.lg);

  useEffect(() => {
    const target = globalThis as unknown as {
      addEventListener?: (type: string, handler: (event: { key: string }) => void) => void;
      removeEventListener?: (type: string, handler: (event: { key: string }) => void) => void;
    };
    const onKey = (event: { key: string }) => {
      if (event.key === "Escape") goBack();
    };
    target.addEventListener?.("keydown", onKey);
    return () => target.removeEventListener?.("keydown", onKey);
  }, []);

  return (
    <View style={styles.root}>
      <Pressable style={[StyleSheet.absoluteFill, { backgroundColor: colors.overlay }]} onPress={goBack} accessibilityLabel="Close dialog" />
      <View
        accessibilityViewIsModal
        style={[styles.card, shadow, { width: frameWidth, height: frameHeight, backgroundColor: colors.bg, borderColor: colors.hairline }]}
      >
        {children}
        {showClose ? (
          <Pressable onPress={goBack} accessibilityRole="button" accessibilityLabel="Close" style={[styles.close, { backgroundColor: colors.surfaceAlt }]}>
            <Icon name="close" size={16} color={colors.ink} />
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, alignItems: "center", justifyContent: "center" },
  card: { borderRadius: radius.xl, overflow: "hidden", borderWidth: StyleSheet.hairlineWidth },
  close: {
    position: "absolute",
    top: space.lg,
    right: space.lg,
    width: 34,
    height: 34,
    borderRadius: 17,
    alignItems: "center",
    justifyContent: "center",
  },
});
