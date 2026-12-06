import type { ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import { useLayout } from "@/lib/layout";
import { useTheme } from "@/lib/theme";
import { BottomNav, SideNav } from "./WebNav";

export function WebShell({ children }: { children: ReactNode }) {
  const { isWide } = useLayout();
  const { colors } = useTheme();
  if (isWide) {
    return (
      <View style={[styles.row, { backgroundColor: colors.bg }]}>
        <SideNav />
        <View style={styles.main}>{children}</View>
      </View>
    );
  }
  return (
    <View style={[styles.column, { backgroundColor: colors.bg }]}>
      <View style={styles.main}>{children}</View>
      <BottomNav />
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flex: 1, flexDirection: "row", height: "100%" },
  column: { flex: 1, height: "100%" },
  main: { flex: 1, overflow: "hidden" },
});
