import { router, useLocalSearchParams } from "expo-router";
import { KeyboardAvoidingView, ScrollView, StyleSheet, View } from "react-native";
import { ModalFrame } from "@/components/ModalFrame";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { ItemForm } from "@/components/ItemForm";
import { ModalHeader } from "@/components/ModalHeader";
import { StatusPill } from "@/components/StatusPill";
import { Banner, Skeleton } from "@/components/Surfaces";
import { Tap, haptic } from "@/components/Tap";
import { Text } from "@/components/Text";
import { ApiError, apiRequest, appendImage, describeError } from "@/lib/api";
import { confirmAction, notify } from "@/lib/dialog";
import { formatDate } from "@/lib/format";
import { changedFields } from "@/lib/inventory";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import type { InventoryItem, MatchPage } from "@/lib/types";
import { useResource } from "@/lib/useResource";
import { goBack } from "@/lib/navigation";

export default function ItemScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { colors } = useTheme();
  const { refresh } = useSession();
  const item = useResource(() => apiRequest<InventoryItem>(`/api/v1/inventory/${id}`), [id]);
  const matches = useResource(() => apiRequest<MatchPage>(`/api/v1/inventory/${id}/matches?limit=20`), [id]);

  async function confirmDelete() {
    const ok = await confirmAction({
      title: "Delete this item?",
      message: "Its photo and any matches are removed too.",
      confirmLabel: "Delete",
      destructive: true,
    });
    if (!ok) return;
    try {
      await apiRequest(`/api/v1/inventory/${id}`, { method: "DELETE" });
      haptic("success");
      void refresh();
      goBack();
    } catch (error) {
      notify("Could not delete", describeError(error));
    }
  }

  return (
    <ModalFrame height={900} width={640} showClose={false}>
      <KeyboardAvoidingView behavior="padding" style={styles.flex}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
          <ModalHeader title={item.data?.name ?? "Item"} subtitle={item.data ? `Revision ${item.data.revision} · ${item.data.index_status.replaceAll("_", " ")}` : undefined} />
          {item.loading ? (
            <View style={styles.gap}>
              <Skeleton height={96} />
              <Skeleton height={62} />
              <Skeleton height={62} />
            </View>
          ) : item.error || !item.data ? (
            <Banner tone="matched" action={{ label: "Retry", onPress: () => void item.reload() }}>
              {item.error ?? "Item not found"}
            </Banner>
          ) : (
            <>
              <View style={styles.section}>
                <Text variant="heading">Possible notices</Text>
                {matches.loading ? (
                  <Skeleton height={72} />
                ) : matches.data?.items.length ? (
                  matches.data.items.map((match) => (
                    <Tap
                      key={match.id}
                      onPress={() => router.push({ pathname: "/recall/[id]", params: { id: match.recall_id, product: match.product_id } })}
                      scaleTo={0.985}
                      style={[styles.match, { backgroundColor: colors.surface, borderColor: colors.hairline }]}
                    >
                      <View style={styles.flex}>
                        <StatusPill status={match.status} />
                        <Text variant="headline" numberOfLines={2} style={styles.matchTitle}>
                          {match.recall_title}
                        </Text>
                        <Text variant="caption" tint="muted">
                          {match.product_name} · {formatDate(match.recall_date)}
                        </Text>
                      </View>
                      <Icon name="chevron.right" size={13} color={colors.inkMuted} weight="semibold" />
                    </Tap>
                  ))
                ) : (
                  <View style={[styles.clear, { backgroundColor: colors.surfaceAlt }]}>
                    <Icon name="checkmark.circle.fill" size={18} color={colors.success} />
                    <Text variant="callout" tint="soft" style={styles.flex}>
                      No candidate notices right now. That is not a safety guarantee.
                    </Text>
                  </View>
                )}
              </View>
              <View style={styles.section}>
                <Text variant="heading">Details</Text>
                <ItemForm
                  initial={item.data}
                  submitLabel="Save changes"
                  onSubmit={async (input, image) => {
                    const current = item.data!;
                    const changes = { ...changedFields(current, input), expected_revision: current.revision };
                    let updated: InventoryItem;
                    try {
                      if (image) {
                        const form = new FormData();
                        form.append("item", JSON.stringify(changes));
                        await appendImage(form, "image", image);
                        updated = await apiRequest<InventoryItem>(`/api/v1/inventory/${id}`, { method: "PATCH", form });
                      } else {
                        updated = await apiRequest<InventoryItem>(`/api/v1/inventory/${id}`, { method: "PATCH", json: changes });
                      }
                    } catch (error) {
                      if (error instanceof ApiError && error.status === 409) {
                        void item.reload();
                        throw new Error("This item changed somewhere else. The latest version is loaded — review and save again.");
                      }
                      throw new Error(describeError(error));
                    }
                    item.setData(() => updated);
                    void refresh();
                    goBack();
                  }}
                />
              </View>
              <Button label="Delete item" variant="danger" icon="trash" onPress={() => void confirmDelete()} style={styles.delete} />
            </>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </ModalFrame>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.xl, paddingTop: space.xxl, paddingBottom: 80, gap: space.lg },
  gap: { gap: space.md },
  section: { gap: space.md },
  match: { flexDirection: "row", alignItems: "center", gap: space.md, borderWidth: 1, borderRadius: radius.md, padding: space.lg },
  matchTitle: { marginTop: space.sm },
  clear: { flexDirection: "row", alignItems: "center", gap: space.md, padding: space.lg, borderRadius: radius.md },
  delete: { marginTop: space.md },
});
