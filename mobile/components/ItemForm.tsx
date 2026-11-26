import DateTimePicker from "@react-native-community/datetimepicker";
import { Image } from "expo-image";
import { useState } from "react";
import { StyleSheet, Switch, View } from "react-native";
import { getApiBaseUrl } from "@/lib/api";
import { absoluteUrl } from "@/lib/config";
import { toIsoDate } from "@/lib/format";
import { pickImage } from "@/lib/media";
import { radius, space, useTheme } from "@/lib/theme";
import { emptyInput } from "@/lib/inventory";
import type { InventoryInput, InventoryItem, PickedImage } from "@/lib/types";
import { Button } from "./Button";
import { Field } from "./Field";
import { Icon } from "./Icon";
import { Banner } from "./Surfaces";
import { Tap, haptic } from "./Tap";
import { Text } from "./Text";

type Props = {
  initial: InventoryItem | null;
  submitLabel: string;
  onSubmit: (input: InventoryInput, image: PickedImage | null) => Promise<void>;
};

export function ItemForm({ initial, submitLabel, onSubmit }: Props) {
  const { colors } = useTheme();
  const [input, setInput] = useState<InventoryInput>(emptyInput(initial));
  const [image, setImage] = useState<PickedImage | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showDate, setShowDate] = useState(false);
  const existingImage = initial?.has_image ? absoluteUrl(getApiBaseUrl(), initial.image_url) : null;
  const preview = image?.uri ?? existingImage;

  const set = <K extends keyof InventoryInput>(key: K, value: InventoryInput[K]) => setInput((current) => ({ ...current, [key]: value }));
  const text = (key: "brand" | "model" | "upc" | "serial" | "category") => (value: string) => set(key, value.trim() ? value : null);

  async function choose(source: "camera" | "library") {
    try {
      const picked = await pickImage(source);
      if (picked) setImage(picked);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not read that photo");
    }
  }

  async function submit() {
    if (!input.name.trim()) {
      haptic("warning");
      setError("Give the item a name, e.g. “Kitchen space heater”.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ ...input, name: input.name.trim(), description: input.description.trim() }, image);
      haptic("success");
    } catch (caught) {
      haptic("warning");
      setError(caught instanceof Error ? caught.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={styles.form}>
      {error ? <Banner tone="matched" icon="exclamationmark.triangle.fill">{error}</Banner> : null}
      <View style={styles.photoRow}>
        <View style={[styles.photo, { backgroundColor: colors.surfaceAlt }]}>
          {preview ? <Image source={{ uri: preview }} style={StyleSheet.absoluteFill} contentFit="cover" transition={200} /> : <Icon name="photo" size={26} color={colors.inkMuted} />}
        </View>
        <View style={styles.photoActions}>
          <Text variant="headline">Photo</Text>
          <Text variant="caption" tint="soft">
            Optional. Location data is removed before it is stored.
          </Text>
          <View style={styles.inline}>
            <Button label="Camera" icon="camera.fill" size="sm" variant="secondary" onPress={() => void choose("camera")} />
            <Button label="Library" icon="photo.on.rectangle" size="sm" variant="secondary" onPress={() => void choose("library")} />
          </View>
        </View>
      </View>
      <Field testID="item-name" label="Name" value={input.name} onChangeText={(v) => set("name", v)} placeholder="Kitchen space heater" maxLength={120} />
      <Field label="Brand" value={input.brand ?? ""} onChangeText={text("brand")} maxLength={120} />
      <View style={styles.pair}>
        <View style={styles.flex}>
          <Field label="Model" mono value={input.model ?? ""} onChangeText={text("model")} autoCapitalize="characters" autoCorrect={false} maxLength={120} />
        </View>
        <View style={styles.flex}>
          <Field label="UPC" mono value={input.upc ?? ""} onChangeText={text("upc")} keyboardType="number-pad" maxLength={32} />
        </View>
      </View>
      <Field
        label="Serial number"
        mono
        value={input.serial ?? ""}
        onChangeText={text("serial")}
        placeholder={initial?.serial_masked ? `Saved: ${initial.serial_masked}` : "Optional"}
        hint="Encrypted at rest and always shown masked."
        autoCapitalize="characters"
        autoCorrect={false}
        maxLength={120}
      />
      <Tap onPress={() => setShowDate((v) => !v)} haptic="selection" scaleTo={0.99} accessibilityLabel="Purchase date" style={[styles.dateRow, { backgroundColor: colors.surface, borderColor: colors.hairline }]}>
        <Icon name="calendar" size={18} color={colors.inkMuted} />
        <View style={styles.flex}>
          <Text variant="micro" tint="muted">
            PURCHASE DATE
          </Text>
          <Text variant="body" tint={input.purchase_date ? "ink" : "muted"}>
            {input.purchase_date ?? "Not set"}
          </Text>
        </View>
        {input.purchase_date ? (
          <Tap onPress={() => set("purchase_date", null)} haptic="selection" accessibilityLabel="Clear purchase date" hitSlop={10}>
            <Icon name="xmark.circle.fill" size={18} color={colors.inkMuted} />
          </Tap>
        ) : null}
      </Tap>
      {showDate ? (
        <DateTimePicker
          value={input.purchase_date ? new Date(`${input.purchase_date}T12:00:00`) : new Date()}
          mode="date"
          display="inline"
          maximumDate={new Date()}
          accentColor={colors.ink}
          onChange={(_, date) => {
            if (date) set("purchase_date", toIsoDate(date));
          }}
        />
      ) : null}
      <Field label="Notes" value={input.description} onChangeText={(v) => set("description", v)} multiline maxLength={500} placeholder="Colour, where it is, anything that helps" />
      <View style={[styles.optIn, { backgroundColor: colors.surface, borderColor: colors.hairline }]}>
        <View style={styles.flex}>
          <Text variant="headline">Watch for new notices</Text>
          <Text variant="caption" tint="soft">
            Alerts need strict identifier evidence. Turn off to keep the item private and unmatched.
          </Text>
        </View>
        <Switch value={input.opt_in} onValueChange={(v) => set("opt_in", v)} trackColor={{ true: colors.primary, false: colors.surfaceAlt }} thumbColor="#FFFFFF" accessibilityLabel="Watch for new notices" />
      </View>
      <Button testID="item-save" label={submitLabel} onPress={() => void submit()} loading={busy} />
    </View>
  );
}

const styles = StyleSheet.create({
  form: { gap: space.md },
  photoRow: { flexDirection: "row", gap: space.lg, alignItems: "center", marginBottom: space.sm },
  photo: { width: 96, height: 96, borderRadius: radius.lg, alignItems: "center", justifyContent: "center", overflow: "hidden" },
  photoActions: { flex: 1, gap: 4 },
  inline: { flexDirection: "row", gap: space.sm, marginTop: space.sm },
  pair: { flexDirection: "row", gap: space.md },
  flex: { flex: 1 },
  dateRow: { flexDirection: "row", alignItems: "center", gap: space.md, borderWidth: 1, borderRadius: radius.md, paddingHorizontal: space.lg, paddingVertical: 12 },
  optIn: { flexDirection: "row", alignItems: "center", gap: space.md, borderWidth: 1, borderRadius: radius.md, padding: space.lg },
});
