import { router } from "expo-router";
import { ScrollView, StyleSheet } from "react-native";
import { Button } from "./Button";
import { EmptyState } from "./Surfaces";
import { space, useTheme } from "@/lib/theme";

export function SignedOut({ icon, title, body }: { icon: string; title: string; body: string }) {
  const { colors } = useTheme();
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.content}>
      <EmptyState icon={icon} title={title} body={body}>
        <Button label="Sign in" onPress={() => router.push("/login")} />
      </EmptyState>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { flexGrow: 1, justifyContent: "center", padding: space.xl },
});
