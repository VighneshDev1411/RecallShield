import { router, usePathname, type Href } from "expo-router";
import { Pressable, StyleSheet, View, type PressableStateCallbackType } from "react-native";
import { initials } from "@/lib/format";
import { NAV_WIDTH } from "@/lib/layout";
import { AUTO_SIGN_IN } from "@/lib/config";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import { Icon, type IconName } from "./Icon";
import { LiveIndicator } from "./LiveIndicator";
import { Avatar } from "./Surfaces";
import { Text } from "./Text";

type NavItem = { href: Href; label: string; icon: IconName; activeIcon: IconName; match: (path: string) => boolean };

export const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Search",
    icon: "search",
    activeIcon: "search",
    match: (p) => p === "/" || p.startsWith("/results") || p.startsWith("/recall") || p.startsWith("/why"),
  },
  { href: "/items", label: "My items", icon: "cube-outline", activeIcon: "cube", match: (p) => p.startsWith("/items") || p.startsWith("/item/") },
  { href: "/alerts", label: "Alerts", icon: "notifications-outline", activeIcon: "notifications", match: (p) => p.startsWith("/alerts") },
  { href: "/profile", label: "Profile", icon: "person-circle-outline", activeIcon: "person-circle", match: (p) => p.startsWith("/profile") || p.startsWith("/login") },
  { href: "/research", label: "Research", icon: "bar-chart-outline", activeIcon: "bar-chart-outline", match: (p) => p.startsWith("/research") },
];

type WebState = PressableStateCallbackType & { hovered?: boolean };

export function SideNav() {
  const { colors } = useTheme();
  const pathname = usePathname();
  const { me, unread, lastChecked, logout } = useSession();
  return (
    <View style={[styles.side, { backgroundColor: colors.surface, borderRightColor: colors.hairline }]} accessibilityRole="navigation">
      <Pressable onPress={() => router.navigate("/")} accessibilityRole="link" accessibilityLabel="RecallShield home" style={styles.brand}>
        <View style={[styles.logo, { backgroundColor: colors.accent }]}>
          <Icon name="shield-checkmark" size={20} color="#FFFFFF" />
        </View>
        <Text variant="heading">RecallShield</Text>
      </Pressable>
      <View style={styles.items}>
        {NAV_ITEMS.map((item) => {
          const active = item.match(pathname);
          return (
            <Pressable
              key={item.label}
              testID={`nav-${item.label}`}
              onPress={() => router.navigate(item.href)}
              accessibilityRole="link"
              accessibilityState={{ selected: active }}
              accessibilityLabel={item.label}
              style={(state) => {
                const { hovered } = state as WebState;
                return [styles.item, { backgroundColor: active ? colors.surfaceAlt : hovered ? colors.bg : "transparent" }];
              }}
            >
              <Icon name={active ? item.activeIcon : item.icon} size={20} color={active ? colors.ink : colors.inkSoft} />
              <Text variant="headline" weight={active ? "700" : "500"} tint={active ? "ink" : "soft"} style={styles.flex}>
                {item.label}
              </Text>
              {item.label === "Alerts" && unread > 0 ? (
                <View style={[styles.badge, { backgroundColor: colors.accent }]}>
                  <Text variant="micro" color="#FFFFFF">
                    {unread > 99 ? "99+" : String(unread)}
                  </Text>
                </View>
              ) : null}
            </Pressable>
          );
        })}
      </View>
      <View style={styles.flex} />
      <View style={[styles.account, { borderTopColor: colors.hairline }]}>
        {me ? (
          <>
            <LiveIndicator label="Live" since={lastChecked} />
            <View style={styles.user}>
              <Avatar text={initials(me.email)} size={36} />
              <View style={styles.flex}>
                <Text variant="caption" weight="700" numberOfLines={1}>
                  {me.email}
                </Text>
                {AUTO_SIGN_IN ? (
                  <Text variant="caption" tint="muted">
                    Demo account
                  </Text>
                ) : (
                  <Pressable onPress={() => void logout()} accessibilityRole="button">
                    <Text variant="caption" tint="muted" style={styles.underline}>
                      Sign out
                    </Text>
                  </Pressable>
                )}
              </View>
            </View>
          </>
        ) : AUTO_SIGN_IN ? null : (
          <Pressable
            onPress={() => router.push("/login")}
            accessibilityRole="button"
            style={[styles.signIn, { backgroundColor: colors.primary }]}
          >
            <Text variant="headline" color={colors.onPrimary}>
              Sign in
            </Text>
          </Pressable>
        )}
      </View>
    </View>
  );
}

export function BottomNav() {
  const { colors } = useTheme();
  const pathname = usePathname();
  const { unread } = useSession();
  return (
    <View style={[styles.bottom, { backgroundColor: colors.surface, borderTopColor: colors.hairline }]} accessibilityRole="navigation">
      {NAV_ITEMS.map((item) => {
        const active = item.match(pathname);
        return (
          <Pressable
            key={item.label}
            onPress={() => router.navigate(item.href)}
            accessibilityRole="link"
            accessibilityState={{ selected: active }}
            accessibilityLabel={item.label}
            style={styles.bottomItem}
          >
            <View>
              <Icon name={active ? item.activeIcon : item.icon} size={22} color={active ? colors.ink : colors.inkMuted} />
              {item.label === "Alerts" && unread > 0 ? <View style={[styles.dot, { backgroundColor: colors.accent }]} /> : null}
            </View>
            <Text variant="micro" tint={active ? "ink" : "muted"}>
              {item.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  side: { width: NAV_WIDTH, borderRightWidth: StyleSheet.hairlineWidth, paddingHorizontal: space.lg, paddingVertical: space.xxl },
  brand: { flexDirection: "row", alignItems: "center", gap: space.md, paddingHorizontal: space.sm, marginBottom: space.xxl },
  logo: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center" },
  items: { gap: 4 },
  item: { flexDirection: "row", alignItems: "center", gap: space.md, paddingHorizontal: space.md, paddingVertical: 11, borderRadius: radius.md },
  badge: { minWidth: 22, height: 22, borderRadius: 11, paddingHorizontal: 6, alignItems: "center", justifyContent: "center" },
  flex: { flex: 1 },
  account: { borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space.lg, gap: space.md },
  user: { flexDirection: "row", alignItems: "center", gap: space.md },
  underline: { textDecorationLine: "underline" },
  signIn: { height: 46, borderRadius: radius.pill, alignItems: "center", justifyContent: "center" },
  bottom: { flexDirection: "row", borderTopWidth: StyleSheet.hairlineWidth, paddingVertical: 8 },
  bottomItem: { flex: 1, alignItems: "center", gap: 3 },
  dot: { position: "absolute", top: -2, right: -4, width: 8, height: 8, borderRadius: 4 },
});
