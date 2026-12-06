import { router, useFocusEffect } from "expo-router";
import { useCallback } from "react";
import { RefreshControl, ScrollView, StyleSheet, View } from "react-native";
import Animated, { FadeInDown } from "react-native-reanimated";
import { Button } from "@/components/Button";
import { Avatar, Card, Row } from "@/components/Surfaces";
import { haptic } from "@/components/Tap";
import { Text } from "@/components/Text";
import { apiRequest } from "@/lib/api";
import { DEFAULT_API_URL } from "@/lib/config";
import { promptText } from "@/lib/dialog";
import { formatAge, formatCount, formatMonthYear, formatRelative, initials } from "@/lib/format";
import { WIDE_PAGE, useLayout } from "@/lib/layout";
import { useSession } from "@/lib/session";
import { space, useTheme } from "@/lib/theme";
import type { SystemStatus } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export default function ProfileScreen() {
  const { colors } = useTheme();
  const { isWide } = useLayout();
  const { me, apiUrl, logout, refresh, updateApiUrl } = useSession();
  const status = useResource(() => apiRequest<SystemStatus>("/api/v1/system/status"), [apiUrl]);

  useFocusEffect(
    useCallback(() => {
      void refresh();
    }, [refresh]),
  );

  async function editServer() {
    const value = await promptText({
      title: "Server address",
      message: `The RecallShield API this app talks to. On a physical iPhone use your Mac's network address, e.g. http://192.168.1.20:8000. Leave it empty to reset to ${DEFAULT_API_URL}.`,
      defaultValue: apiUrl,
    });
    if (value === null) return;
    await updateApiUrl(value.trim() || DEFAULT_API_URL);
  }

  const corpus = status.data?.corpus;
  const encoders = status.data ? Object.entries(status.data.encoders) : [];

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={isWide ? [WIDE_PAGE, styles.wide] : styles.content}
      refreshControl={<RefreshControl refreshing={status.refreshing} onRefresh={() => void Promise.all([status.refresh(), refresh()])} tintColor={colors.inkMuted} />}
    >
      <Text variant="display">Profile</Text>

      <Animated.View entering={FadeInDown.duration(320)}>
        {me ? (
          <Card style={styles.account}>
            <Avatar text={initials(me.email)} size={56} />
            <View style={styles.flex}>
              <Text variant="heading" numberOfLines={1}>
                {me.email}
              </Text>
              <Text variant="caption" tint="soft">
                {me.is_demo ? "Demo account" : "Account"} · {me.inventory_count} item{me.inventory_count === 1 ? "" : "s"} · {me.unread_notifications} unread
              </Text>
            </View>
          </Card>
        ) : (
          <Card style={styles.signedOut}>
            <Text variant="heading">Sign in for alerts</Text>
            <Text variant="callout" tint="soft">
              Search works without an account. Sign in to keep a private item list and get matched when new notices arrive.
            </Text>
            <Button label="Sign in" onPress={() => router.push("/login")} />
          </Card>
        )}
      </Animated.View>

      <Animated.View entering={FadeInDown.delay(60).duration(320)}>
        <Text variant="heading" style={styles.sectionTitle}>
          Data
        </Text>
        <Card style={styles.list}>
          <Row icon="shield.lefthalf.filled" title="Snapshot" value={status.data ? formatAge(status.data.freshness.age_hours) : status.error ? "Unavailable" : "…"} />
          <Row icon="doc.text" title="Notices" value={corpus ? formatCount(corpus.recalls) : "…"} />
          <Row icon="calendar" title="Coverage" value={corpus ? `${formatMonthYear(corpus.recall_date_min)} – ${formatMonthYear(corpus.recall_date_max)}` : "…"} />
          <Row icon="clock.arrow.circlepath" title="Last import" value={formatRelative(status.data?.snapshot.last_ingested_at)} />
          <Row
            icon="sparkles"
            title="Encoders"
            value={encoders.length ? `${encoders.filter(([, e]) => e.loaded).length}/${encoders.length} loaded` : "…"}
            last
          />
        </Card>
      </Animated.View>

      <Animated.View entering={FadeInDown.delay(120).duration(320)}>
        <Text variant="heading" style={styles.sectionTitle}>
          App
        </Text>
        <Card style={styles.list}>
          <Row icon="chart.bar.xaxis" title="Research results" onPress={() => router.push("/research")} />
          <Row icon="server.rack" title="Server" value={apiUrl.replace(/^https?:\/\//, "")} onPress={() => void editServer()} last />
        </Card>
      </Animated.View>

      {me ? (
        <Button
          label="Sign out"
          variant="ghost"
          onPress={() => {
            haptic("light");
            void logout();
          }}
        />
      ) : null}

      <Text variant="caption" tint="muted" align="center" style={styles.footer}>
        {status.data?.disclaimer ?? "RecallShield summarises official CPSC notices. Always confirm with the official notice before acting."}
      </Text>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  wide: { maxWidth: 820, gap: space.xl },
  content: { padding: space.xl, paddingTop: space.md, gap: space.xl, paddingBottom: 120 },
  account: { flexDirection: "row", alignItems: "center", gap: space.lg },
  signedOut: { gap: space.md },
  flex: { flex: 1, gap: 2 },
  sectionTitle: { marginBottom: space.md },
  list: { paddingVertical: 0 },
  footer: { paddingHorizontal: space.lg },
});
