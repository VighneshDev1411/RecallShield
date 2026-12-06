import { KeyboardAvoidingView, ScrollView, StyleSheet } from "react-native";
import { ModalFrame } from "@/components/ModalFrame";
import { ItemForm } from "@/components/ItemForm";
import { ModalHeader } from "@/components/ModalHeader";
import { ApiError, apiRequest, appendImage, describeError } from "@/lib/api";
import { useSession } from "@/lib/session";
import { space } from "@/lib/theme";
import type { InventoryItem } from "@/lib/types";
import { goBack } from "@/lib/navigation";

export default function NewItemScreen() {
  const { refresh } = useSession();
  return (
    <ModalFrame height={900} width={640} showClose={false}>
      <KeyboardAvoidingView behavior="padding" style={styles.flex}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets>
          <ModalHeader title="Add an item" subtitle="Model or UPC gives the strongest evidence." />
          <ItemForm
            initial={null}
            submitLabel="Save item"
            onSubmit={async (input, image) => {
              const form = new FormData();
              form.append("item", JSON.stringify(input));
              if (image) await appendImage(form, "image", image);
              try {
                await apiRequest<InventoryItem>("/api/v1/inventory", { method: "POST", form });
              } catch (error) {
                throw new Error(error instanceof ApiError ? describeError(error) : "Could not save the item");
              }
              void refresh();
              goBack();
            }}
          />
        </ScrollView>
      </KeyboardAvoidingView>
    </ModalFrame>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  content: { padding: space.xl, paddingTop: space.xxl, paddingBottom: 80 },
});
