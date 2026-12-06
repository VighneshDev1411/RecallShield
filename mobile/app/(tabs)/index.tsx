import { Image } from "expo-image";
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Keyboard, ScrollView, StyleSheet, TextInput, View } from "react-native";
import Animated, { FadeIn, FadeInDown, FadeOut, LinearTransition } from "react-native-reanimated";
import { Button } from "@/components/Button";
import { DateInput } from "@/components/DateInput";
import { Field } from "@/components/Field";
import { Icon } from "@/components/Icon";
import { LatestRecalls } from "@/components/LatestRecalls";
import { LiveIndicator } from "@/components/LiveIndicator";
import { Avatar, Banner, Card } from "@/components/Surfaces";
import { Tap, haptic } from "@/components/Tap";
import { Text } from "@/components/Text";
import { apiRequest, appendImage, describeError } from "@/lib/api";
import { formatAge, formatCount, greeting, initials } from "@/lib/format";
import { CONTENT_MAX, PAGE_PADDING, useLayout } from "@/lib/layout";
import { pickImage } from "@/lib/media";
import { useSearch, type Refinement } from "@/lib/search";
import { useSession } from "@/lib/session";
import { radius, space, useTheme } from "@/lib/theme";
import type { OcrResponse, SearchMode, SystemStatus } from "@/lib/types";
import { useCountUp } from "@/lib/useCountUp";
import { useResource } from "@/lib/useResource";

const MODES: { id: SearchMode; label: string; icon: string; hint: string }[] = [
  { id: "describe", label: "Describe", icon: "text.alignleft", hint: "Plain words work best — what it is, colour, brand." },
  { id: "photo", label: "Photo", icon: "camera.fill", hint: "Snap the product. The photo is used for this search only." },
  { id: "identifier", label: "Model · UPC", icon: "barcode.viewfinder", hint: "Exact identifiers printed on the label or box." },
  { id: "receipt", label: "Receipt", icon: "doc.text", hint: "Paste one product line from a receipt. Nothing is stored." },
];

const SUGGESTIONS = ["portable charger", "baby walker", "space heater", "A1263", "kids bike helmet"];

const STATUS_POLL_MS = 15000;

const LAYOUT = LinearTransition.springify().damping(20).stiffness(180);

export default function SearchScreen() {
  const { colors, shadow } = useTheme();
  const { isWide, isWeb } = useLayout();
  const { me } = useSession();
  const { draft, setDraft, run, recent } = useSearch();
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [ocr, setOcr] = useState<OcrResponse | null>(null);
  const [ocrBusy, setOcrBusy] = useState(false);
  const [showDate, setShowDate] = useState(false);
  const [validation, setValidation] = useState<string | null>(null);
  const [statusAt, setStatusAt] = useState<Date | null>(null);
  const status = useResource(async () => {
    const current = await apiRequest<SystemStatus>("/api/v1/system/status");
    setStatusAt(new Date());
    return current;
  }, []);
  const { refresh: refreshStatus } = status;
  useEffect(() => {
    const timer = setInterval(() => void refreshStatus(), STATUS_POLL_MS);
    return () => clearInterval(timer);
  }, [refreshStatus]);

  const mode = MODES.find((m) => m.id === draft.mode) ?? MODES[0]!;
  const setRefinement = (patch: Partial<Refinement>) => setDraft((d) => ({ ...d, refinement: { ...d.refinement, ...patch } }));

  async function submit(override?: Parameters<typeof run>[0]) {
    Keyboard.dismiss();
    setValidation(null);
    const merged = { ...draft, ...override };
    const ok =
      merged.text.trim() ||
      (merged.mode === "photo" && merged.image) ||
      merged.refinement.model.trim() ||
      merged.refinement.upc.trim() ||
      merged.refinement.brand.trim();
    if (!ok) {
      haptic("warning");
      setValidation(merged.mode === "photo" ? "Add a photo or a short description first." : "Type a description, model or UPC first.");
      return;
    }
    router.push("/results");
    await run(override);
  }

  async function choosePhoto(source: "camera" | "library") {
    try {
      const image = await pickImage(source);
      if (!image) return;
      setOcr(null);
      setDraft((d) => ({ ...d, image, suggestedModel: null }));
      haptic("success");
    } catch (error) {
      setValidation(describeError(error));
    }
  }

  async function readText() {
    if (!draft.image) return;
    setOcrBusy(true);
    setOcr(null);
    const form = new FormData();
    await appendImage(form, "image", draft.image);
    try {
      setOcr(await apiRequest<OcrResponse>("/api/v1/ocr", { method: "POST", form }));
    } catch (error) {
      setOcr({ available: false, lines: [], suggestions: [], note: describeError(error) });
    } finally {
      setOcrBusy(false);
    }
  }

  const corpus = status.data?.corpus;

  const headerBlock = (
      <Animated.View entering={FadeInDown.duration(380)} style={styles.header}>
        <View style={styles.headerText}>
          <Text variant="caption" tint="muted">
            {greeting()}
          </Text>
          <Text variant="display">Is it recalled?</Text>
        </View>
        {isWide ? null : (
        <Tap onPress={() => router.push(me ? "/profile" : "/login")} accessibilityLabel={me ? "Profile" : "Sign in"} haptic="selection">
          {me ? (
            <Avatar text={initials(me.email)} />
          ) : (
            <View style={[styles.signIn, { backgroundColor: colors.surface, borderColor: colors.hairline }]}>
              <Text variant="caption" weight="700">
                Sign in
              </Text>
            </View>
          )}
        </Tap>
        )}
      </Animated.View>
  );

  const composerBlock = (
    <>
      <Animated.View entering={FadeInDown.delay(60).duration(380)} style={[styles.searchBar, shadow, { backgroundColor: colors.surface }]}>
        <Icon name="magnifyingglass" size={20} color={colors.ink} weight="semibold" />
        <TextInput
          testID="search-input"
          value={draft.text}
          onChangeText={(text) => setDraft((d) => ({ ...d, text }))}
          placeholder={draft.mode === "receipt" ? "ANKER PWRCORE 10K A1263  27.99" : draft.mode === "describe" ? "What product do you have?" : "Optional description"}
          placeholderTextColor={colors.inkMuted}
          returnKeyType="search"
          onSubmitEditing={() => void submit()}
          maxLength={500}
          accessibilityLabel={draft.mode === "receipt" ? "Receipt line" : "Describe the product"}
          style={[styles.searchInput, { color: colors.ink, fontFamily: draft.mode === "receipt" ? "Menlo" : undefined }]}
        />
        {draft.text ? (
          <Tap onPress={() => setDraft((d) => ({ ...d, text: "" }))} haptic="selection" accessibilityLabel="Clear search" hitSlop={10}>
            <Icon name="xmark.circle.fill" size={18} color={colors.inkMuted} />
          </Tap>
        ) : null}
      </Animated.View>

      <Animated.View entering={FadeInDown.delay(120).duration(380)} style={styles.modes}>
        {MODES.map((item) => {
          const active = item.id === draft.mode;
          return (
            <Tap
              key={item.id}
              testID={`mode-${item.id}`}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel={item.label}
              onPress={() => setDraft((d) => ({ ...d, mode: item.id }))}
              haptic="selection"
              style={[
                styles.mode,
                { backgroundColor: active ? colors.primary : colors.surface, borderColor: active ? colors.primary : colors.hairline },
              ]}
            >
              <Icon name={item.icon} size={22} color={active ? colors.onPrimary : colors.ink} weight="semibold" />
              <Text variant="caption" weight="700" color={active ? colors.onPrimary : colors.ink} numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.85} style={styles.modeLabel}>
                {isWeb && !isWide && item.id === "identifier" ? "Model" : item.label}
              </Text>
            </Tap>
          );
        })}
      </Animated.View>

      <Animated.View layout={LAYOUT}>
        <Text variant="caption" tint="soft" style={styles.hint}>
          {mode.hint}
        </Text>
      </Animated.View>

      {draft.mode === "photo" ? (
        <Animated.View key="photo" entering={FadeIn.duration(220)} exiting={FadeOut.duration(120)} layout={LAYOUT}>
          <Card style={styles.panel}>
            {draft.image ? (
              <View style={styles.photoRow}>
                <Image source={{ uri: draft.image.uri }} style={styles.photo} contentFit="cover" transition={200} accessibilityLabel="Selected product photo" />
                <View style={styles.photoActions}>
                  <Text variant="headline">Photo ready</Text>
                  <Text variant="caption" tint="soft">
                    Used only for this search, never saved.
                  </Text>
                  <View style={styles.inlineButtons}>
                    <Button label={ocrBusy ? "Reading…" : "Read text"} icon="text.viewfinder" size="sm" variant="secondary" onPress={() => void readText()} loading={ocrBusy} />
                    <Button label="Remove" size="sm" variant="ghost" onPress={() => setDraft((d) => ({ ...d, image: null, suggestedModel: null }))} />
                  </View>
                </View>
              </View>
            ) : (
              <View style={styles.photoPick}>
                {isWide ? null : (
                  <Tap onPress={() => void choosePhoto("camera")} style={[styles.pickTile, { backgroundColor: colors.surfaceAlt }]} accessibilityLabel="Take a photo">
                    <Icon name="camera.fill" size={26} color={colors.ink} />
                    <Text variant="headline">Take photo</Text>
                  </Tap>
                )}
                <Tap onPress={() => void choosePhoto("library")} style={[styles.pickTile, { backgroundColor: colors.surfaceAlt }]} accessibilityLabel={isWide ? "Upload a photo" : "Choose from library"}>
                  <Icon name="photo.on.rectangle" size={26} color={colors.ink} />
                  <Text variant="headline">{isWide ? "Upload a photo" : "Library"}</Text>
                  {isWide ? (
                    <Text variant="caption" tint="muted">
                      JPG, PNG or WebP · used for this search only
                    </Text>
                  ) : null}
                </Tap>
              </View>
            )}
            {ocr ? (
              <Animated.View entering={FadeIn} style={[styles.ocr, { backgroundColor: colors.surfaceAlt }]}>
                <Text variant="caption" tint="soft">
                  {ocr.note}
                </Text>
                {ocr.suggestions.length ? (
                  <View style={styles.chips}>
                    {ocr.suggestions.map((item) => (
                      <Tap
                        key={`${item.kind}-${item.value}`}
                        onPress={() => {
                          setRefinement(item.kind === "model" ? { model: item.value } : { upc: item.value });
                          setDetailsOpen(true);
                        }}
                        style={[styles.chip, { backgroundColor: colors.surface, borderColor: colors.hairline }]}
                        accessibilityLabel={`Confirm ${item.kind} ${item.value}`}
                      >
                        <Icon name="checkmark" size={12} color={colors.ink} weight="bold" />
                        <Text variant="caption" weight="600" style={styles.mono}>
                          {item.kind} {item.value}
                        </Text>
                      </Tap>
                    ))}
                  </View>
                ) : ocr.available ? (
                  <Text variant="caption" tint="muted">
                    No identifiers found. Visual search still works.
                  </Text>
                ) : null}
              </Animated.View>
            ) : null}
          </Card>
        </Animated.View>
      ) : null}

      {draft.mode === "identifier" ? (
        <Animated.View key="identifier" entering={FadeIn.duration(220)} exiting={FadeOut.duration(120)} layout={LAYOUT} style={styles.fields}>
          <Field label="Model number" icon="number" mono value={draft.refinement.model} onChangeText={(model) => setRefinement({ model })} placeholder="A1263" autoCapitalize="characters" autoCorrect={false} onClear={() => setRefinement({ model: "" })} />
          <Field label="UPC / barcode" icon="barcode.viewfinder" mono value={draft.refinement.upc} onChangeText={(upc) => setRefinement({ upc })} placeholder="12-digit UPC" keyboardType="number-pad" onClear={() => setRefinement({ upc: "" })} />
          <Field label="Brand" icon="tag.fill" value={draft.refinement.brand} onChangeText={(brand) => setRefinement({ brand })} placeholder="Optional" onClear={() => setRefinement({ brand: "" })} />
        </Animated.View>
      ) : null}

      <Animated.View layout={LAYOUT}>
        <Tap
          onPress={() => setDetailsOpen((open) => !open)}
          haptic="selection"
          scaleTo={0.99}
          accessibilityLabel={detailsOpen ? "Hide confirmed details" : "Add confirmed details"}
          style={[styles.detailsToggle, { borderColor: colors.hairline }]}
        >
          <Icon name="slider.horizontal.3" size={16} color={colors.ink} />
          <Text variant="headline" style={styles.flex}>
            Confirmed details
          </Text>
          <Text variant="caption" tint="muted">
            {detailsOpen ? "Hide" : "Serial, date, region"}
          </Text>
          <Icon name={detailsOpen ? "chevron.up" : "chevron.down"} size={13} color={colors.inkMuted} weight="semibold" />
        </Tap>
      </Animated.View>

      {detailsOpen ? (
        <Animated.View entering={FadeInDown.duration(240)} exiting={FadeOut.duration(120)} layout={LAYOUT} style={styles.fields}>
          {draft.mode !== "identifier" ? (
            <>
              <Field label="Model" mono value={draft.refinement.model} onChangeText={(model) => setRefinement({ model })} autoCapitalize="characters" autoCorrect={false} onClear={() => setRefinement({ model: "" })} />
              <Field label="Brand" value={draft.refinement.brand} onChangeText={(brand) => setRefinement({ brand })} onClear={() => setRefinement({ brand: "" })} />
            </>
          ) : null}
          <Field label="Serial number" hint="Kept private and masked in every response." mono value={draft.refinement.serial} onChangeText={(serial) => setRefinement({ serial })} autoCapitalize="characters" autoCorrect={false} onClear={() => setRefinement({ serial: "" })} />
          <View style={[styles.dateRow, { backgroundColor: colors.surface, borderColor: colors.hairline }]}>
            <Tap onPress={() => setShowDate((v) => !v)} haptic="selection" scaleTo={0.99} accessibilityLabel="Purchase date" style={styles.dateMain}>
              <Icon name="calendar" size={18} color={colors.inkMuted} />
              <View style={styles.flex}>
                <Text variant="micro" tint="muted">
                  PURCHASE DATE
                </Text>
                <Text variant="body" tint={draft.refinement.purchaseDate ? "ink" : "muted"}>
                  {draft.refinement.purchaseDate || "Not set"}
                </Text>
              </View>
            </Tap>
            {draft.refinement.purchaseDate ? (
              <Tap onPress={() => setRefinement({ purchaseDate: "" })} haptic="selection" accessibilityLabel="Clear purchase date" hitSlop={10}>
                <Icon name="xmark.circle.fill" size={18} color={colors.inkMuted} />
              </Tap>
            ) : null}
          </View>
          {showDate ? (
            <DateInput value={draft.refinement.purchaseDate || null} onChange={(purchaseDate) => setRefinement({ purchaseDate })} label="Purchase date" />
          ) : null}
          <Field label="Region" value={draft.refinement.region} onChangeText={(region) => setRefinement({ region })} autoCapitalize="characters" maxLength={8} />
        </Animated.View>
      ) : null}

      <Animated.View layout={LAYOUT} style={styles.submit}>
        {validation ? (
          <Animated.View entering={FadeIn}>
            <Text variant="caption" tint="accent" align="center">
              {validation}
            </Text>
          </Animated.View>
        ) : null}
        <Button testID="search-submit" label="Search recalls" icon="magnifyingglass" onPress={() => void submit()} />
      </Animated.View>
    </>
  );

  const latestBlock = (
      <Animated.View layout={LAYOUT} style={[styles.section, styles.latest]}>
        <View style={styles.sectionHead}>
          <Text variant="heading">Latest recalls</Text>
          <LiveIndicator label="Live" since={statusAt} healthy={!status.error} />
        </View>
        <LatestRecalls refreshKey={String(corpus?.recalls ?? 0)} variant={isWide ? "grid" : "carousel"} />
      </Animated.View>
  );

  const tryBlock = (
      <Animated.View layout={LAYOUT} style={styles.section}>
        <Text variant="heading">{recent.length ? "Recent" : "Try searching"}</Text>
        {isWide ? (
          <View style={styles.chipWrap}>
          {(recent.length ? recent : SUGGESTIONS).map((item) => (
            <Tap
              key={item}
              onPress={() => {
                const looksLikeModel = /^[A-Z0-9-]{3,}$/.test(item) && /\d/.test(item);
                void submit(
                  looksLikeModel
                    ? { mode: "identifier", text: "", refinement: { ...draft.refinement, model: item } }
                    : { mode: "describe", text: item },
                );
              }}
              haptic="selection"
              style={[styles.chip, styles.chipLarge, { backgroundColor: colors.surface, borderColor: colors.hairline }]}
            >
              <Icon name={recent.length ? "clock.arrow.circlepath" : "sparkles"} size={13} color={colors.inkSoft} />
              <Text variant="callout" weight="500">
                {item}
              </Text>
            </Tap>
          ))}
          </View>
        ) : (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.chips} style={styles.chipScroll}>
          {(recent.length ? recent : SUGGESTIONS).map((item) => (
            <Tap
              key={item}
              onPress={() => {
                const looksLikeModel = /^[A-Z0-9-]{3,}$/.test(item) && /\d/.test(item);
                void submit(
                  looksLikeModel
                    ? { mode: "identifier", text: "", refinement: { ...draft.refinement, model: item } }
                    : { mode: "describe", text: item },
                );
              }}
              haptic="selection"
              style={[styles.chip, styles.chipLarge, { backgroundColor: colors.surface, borderColor: colors.hairline }]}
            >
              <Icon name={recent.length ? "clock.arrow.circlepath" : "sparkles"} size={13} color={colors.inkSoft} />
              <Text variant="callout" weight="500">
                {item}
              </Text>
            </Tap>
          ))}
        </ScrollView>
        )}
      </Animated.View>
  );

  const statsBlock = (
      <Animated.View layout={LAYOUT}>
        {status.error ? (
          <Banner tone="matched" icon="wifi.exclamationmark" title="Server unreachable" action={{ label: "Try again", onPress: () => void status.reload() }}>
            {status.error}
          </Banner>
        ) : corpus ? (
          <Card style={styles.fresh}>
            <View style={styles.freshHead}>
              <View style={[styles.freshIcon, { backgroundColor: status.data?.freshness.stale ? colors.accentSoft : colors.successSoft }]}>
                <Icon name="shield.lefthalf.filled" size={18} color={status.data?.freshness.stale ? colors.accent : colors.success} />
              </View>
              <View style={styles.flex}>
                <Text variant="headline">Official CPSC notices</Text>
                <Text variant="caption" tint="soft">
                  Snapshot {formatAge(status.data?.freshness.age_hours)}
                  {status.data?.freshness.stale ? " · may be out of date" : ""}
                </Text>
              </View>
            </View>
            <View style={styles.stats}>
              <Stat value={corpus.recalls} label="Notices" />
              <Stat value={corpus.active_products} label="Products" />
              <Stat value={corpus.products_with_reviewed_rules} label="With rules" />
            </View>
            <Text variant="caption" tint="muted">
              A missing result never means a product is safe. Always confirm with the official notice.
            </Text>
          </Card>
        ) : null}
      </Animated.View>
  );

  if (isWide) {
    return (
      <ScrollView keyboardShouldPersistTaps="handled" style={{ backgroundColor: colors.bg }} contentContainerStyle={styles.wideContent}>
        <View style={styles.widePage}>
          {headerBlock}
          <View style={styles.wideRow}>
            <View style={styles.wideMain}>{composerBlock}</View>
            <View style={styles.wideSide}>
              {statsBlock}
              {tryBlock}
            </View>
          </View>
          {latestBlock}
        </View>
      </ScrollView>
    );
  }

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode="interactive"
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={styles.content}
    >
      {headerBlock}
      {composerBlock}
      {latestBlock}
      {tryBlock}
      {statsBlock}
    </ScrollView>
  );
}

function Stat({ value, label }: { value: number; label: string }) {
  const shown = useCountUp(value);
  return (
    <View style={styles.stat}>
      <Text variant="title" style={styles.tabular}>
        {formatCount(shown)}
      </Text>
      <Text variant="caption" tint="muted">
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  content: { padding: space.xl, paddingTop: space.md, gap: space.lg, paddingBottom: 120 },
  header: { flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between" },
  headerText: { flex: 1, gap: 2 },
  signIn: { paddingHorizontal: space.lg, paddingVertical: 10, borderRadius: radius.pill, borderWidth: 1 },
  searchBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    height: 62,
    borderRadius: radius.pill,
    paddingHorizontal: space.xl,
  },
  searchInput: { flex: 1, fontSize: 17, fontWeight: "500", height: "100%" },
  modes: { flexDirection: "row", gap: space.sm },
  mode: {
    flex: 1,
    height: 84,
    borderRadius: radius.md,
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    borderWidth: 1,
  },
  modeLabel: { paddingHorizontal: 4 },
  hint: { marginTop: -space.xs, paddingHorizontal: space.xs },
  panel: { gap: space.md },
  photoPick: { flexDirection: "row", gap: space.md },
  pickTile: { flex: 1, height: 118, borderRadius: radius.md, alignItems: "center", justifyContent: "center", gap: space.sm },
  photoRow: { flexDirection: "row", gap: space.lg, alignItems: "center" },
  photo: { width: 104, height: 104, borderRadius: radius.md },
  photoActions: { flex: 1, gap: 4 },
  inlineButtons: { flexDirection: "row", gap: space.sm, marginTop: space.sm, flexWrap: "wrap" },
  ocr: { padding: space.md, borderRadius: radius.md, gap: space.sm },
  chips: { flexDirection: "row", gap: space.sm, flexWrap: "nowrap" },
  chipScroll: { marginHorizontal: -space.xl, paddingHorizontal: space.xl, marginTop: space.md },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: radius.pill,
    paddingHorizontal: space.md,
    paddingVertical: 8,
  },
  chipLarge: { paddingHorizontal: space.lg, paddingVertical: 11 },
  mono: { fontFamily: "Menlo" },
  fields: { gap: space.md },
  detailsToggle: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    paddingVertical: space.lg,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  dateRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: space.md,
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: space.lg,
    paddingVertical: 12,
  },
  dateMain: { flex: 1, flexDirection: "row", alignItems: "center", gap: space.md },
  submit: { gap: space.sm },
  section: { marginTop: space.sm },
  wideContent: { paddingHorizontal: PAGE_PADDING, paddingTop: 36, paddingBottom: 64 },
  widePage: { width: "100%", maxWidth: CONTENT_MAX, alignSelf: "center", gap: space.xxl },
  wideRow: { flexDirection: "row", gap: space.xxl, alignItems: "flex-start" },
  wideMain: { flex: 1, gap: space.lg, minWidth: 0 },
  wideSide: { width: 360, gap: space.xl },
  chipWrap: { flexDirection: "row", flexWrap: "wrap", gap: space.sm, marginTop: space.md },
  latest: { gap: space.md },
  sectionHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  tabular: { fontVariant: ["tabular-nums"] },
  fresh: { gap: space.lg },
  freshHead: { flexDirection: "row", alignItems: "center", gap: space.md },
  freshIcon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  stats: { flexDirection: "row", justifyContent: "space-between" },
  stat: { gap: 2 },
  flex: { flex: 1 },
});
