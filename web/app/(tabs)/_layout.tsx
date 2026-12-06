import { Tabs } from "expo-router/js-tabs";
import { useTheme } from "@/lib/theme";

export default function TabsLayout() {
  const { colors } = useTheme();
  return (
    <Tabs tabBar={() => null} screenOptions={{ headerShown: false, sceneStyle: { backgroundColor: colors.bg } }}>
      <Tabs.Screen name="index" options={{ title: "Search · RecallShield" }} />
      <Tabs.Screen name="items" options={{ title: "My items · RecallShield" }} />
      <Tabs.Screen name="alerts" options={{ title: "Alerts · RecallShield" }} />
      <Tabs.Screen name="profile" options={{ title: "Profile · RecallShield" }} />
    </Tabs>
  );
}
