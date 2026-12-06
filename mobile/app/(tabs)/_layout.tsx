import { Tabs } from "expo-router/js-tabs";
import { NativeTabs } from "expo-router/native-tabs";
import { Platform } from "react-native";
import { useSession } from "@/lib/session";
import { useTheme } from "@/lib/theme";

function WebTabs() {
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

export default function TabsLayout() {
  const { colors } = useTheme();
  const { unread } = useSession();
  if (Platform.OS === "web") return <WebTabs />;
  return (
    <NativeTabs tintColor={colors.ink} badgeBackgroundColor={colors.accent}>
      <NativeTabs.Trigger name="index">
        <NativeTabs.Trigger.Icon sf={{ default: "magnifyingglass", selected: "magnifyingglass" }} />
        <NativeTabs.Trigger.Label>Search</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="items">
        <NativeTabs.Trigger.Icon sf={{ default: "shippingbox", selected: "shippingbox.fill" }} />
        <NativeTabs.Trigger.Label>My items</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="alerts">
        <NativeTabs.Trigger.Icon sf={{ default: "bell", selected: "bell.fill" }} />
        <NativeTabs.Trigger.Label>Alerts</NativeTabs.Trigger.Label>
        {unread > 0 ? <NativeTabs.Trigger.Badge>{unread > 99 ? "99+" : String(unread)}</NativeTabs.Trigger.Badge> : null}
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="profile">
        <NativeTabs.Trigger.Icon sf={{ default: "person.crop.circle", selected: "person.crop.circle.fill" }} />
        <NativeTabs.Trigger.Label>Profile</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
