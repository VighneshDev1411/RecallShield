import { describe, expect, it } from "@jest/globals";
import { changedFields, emptyInput } from "@/lib/inventory";
import { buildMetadata, describeDraft, EMPTY_DRAFT, hasSearchInput, type SearchDraft } from "@/lib/search";
import type { InventoryItem } from "@/lib/types";

const photo = { uri: "file:///p.jpg", mimeType: "image/jpeg", fileName: "p.jpg", width: 10, height: 10 };

function draft(patch: Partial<SearchDraft>): SearchDraft {
  return { ...EMPTY_DRAFT, ...patch, refinement: { ...EMPTY_DRAFT.refinement, ...patch.refinement } };
}

describe("search draft", () => {
  it("requires some input", () => {
    expect(hasSearchInput(EMPTY_DRAFT)).toBe(false);
    expect(hasSearchInput(draft({ text: "  " }))).toBe(false);
    expect(hasSearchInput(draft({ text: "baby walker" }))).toBe(true);
    expect(hasSearchInput(draft({ refinement: { ...EMPTY_DRAFT.refinement, model: "A1263" } }))).toBe(true);
  });

  it("only counts a photo in photo mode", () => {
    expect(hasSearchInput(draft({ mode: "describe", image: photo }))).toBe(false);
    expect(hasSearchInput(draft({ mode: "photo", image: photo }))).toBe(true);
  });

  it("builds metadata with trimmed confirmed facts", () => {
    const metadata = buildMetadata(
      draft({
        mode: "receipt",
        text: "  ANKER A1263 ",
        refinement: { ...EMPTY_DRAFT.refinement, model: " A1263 ", serial: "", purchaseDate: "2024-05-01" },
      }),
    );
    expect(metadata).toMatchObject({
      query_text: "ANKER A1263",
      confirmed_model: "A1263",
      confirmed_serial: null,
      purchase_date: "2024-05-01",
      receipt_line: true,
      region: "US",
      top_k: 10,
    });
  });

  it("drops an OCR suggestion once the user confirms a model", () => {
    expect(buildMetadata(draft({ suggestedModel: "A1263" })).suggested_model).toBe("A1263");
    expect(
      buildMetadata(draft({ suggestedModel: "A1263", refinement: { ...EMPTY_DRAFT.refinement, model: "A1652" } })).suggested_model,
    ).toBeNull();
  });

  it("describes a draft for the results header", () => {
    expect(describeDraft(draft({ mode: "photo", image: photo, text: "walker" }))).toBe("Photo · walker");
    expect(describeDraft(EMPTY_DRAFT)).toBe("Your search");
  });
});

describe("item edits", () => {
  const item = {
    id: "1",
    name: "Heater",
    description: "",
    brand: "Acme",
    model: "H1",
    upc: null,
    purchase_date: null,
    category: null,
    opt_in: true,
    revision: 3,
    serial_masked: "••••12",
  } as unknown as InventoryItem;

  it("sends only changed fields and never re-sends the masked serial", () => {
    const input = { ...emptyInput(item), model: "H2" };
    expect(changedFields(item, input)).toEqual({ model: "H2" });
  });

  it("includes a newly typed serial", () => {
    const input = { ...emptyInput(item), serial: "SN-99" };
    expect(changedFields(item, input)).toEqual({ serial: "SN-99" });
  });
});
