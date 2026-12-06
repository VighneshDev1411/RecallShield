import type { IconName } from "@/components/Icon";
import { router } from "expo-router";
import { ScrollView, StyleSheet } from "react-native";
import { Button } from "./Button";
import { EmptyState } from "./Surfaces";
import { AUTO_SIGN_IN } from "@/lib/config";
import { space, useTheme } from "@/lib/theme";

export function SignedOut({ icon, title, body }: { icon: IconName; title: string; body: string }) {
  const { colors } = useTheme();
  return (
    <ScrollView style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.content}>
      <EmptyState icon={icon} title={title} body={body}>
        {AUTO_SIGN_IN ? null : <Button label="Sign in" onPress={() => router.push("/login")} />}
      </EmptyState>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { flexGrow: 1, justifyContent: "center", padding: space.xl },
});
