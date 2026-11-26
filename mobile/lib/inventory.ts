import type { InventoryInput, InventoryItem } from "./types";

export function emptyInput(item: InventoryItem | null): InventoryInput {
  return {
    name: item?.name ?? "",
    description: item?.description ?? "",
    brand: item?.brand ?? null,
    model: item?.model ?? null,
    upc: item?.upc ?? null,
    serial: null,
    purchase_date: item?.purchase_date ?? null,
    category: item?.category ?? null,
    opt_in: item?.opt_in ?? true,
  };
}

export function changedFields(item: InventoryItem, input: InventoryInput): Partial<InventoryInput> {
  const original = emptyInput(item);
  const changes: Partial<InventoryInput> = {};
  for (const key of Object.keys(input) as (keyof InventoryInput)[]) {
    if (key === "serial") {
      if (input.serial) changes.serial = input.serial;
      continue;
    }
    if (input[key] !== original[key]) (changes as Record<string, unknown>)[key] = input[key];
  }
  return changes;
}
