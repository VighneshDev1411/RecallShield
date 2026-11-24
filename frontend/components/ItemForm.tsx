"use client";

import { useState } from "react";
import type { InventoryInput, InventoryItem } from "@/lib/types";

export function ItemForm({
  item,
  busy,
  error,
  onSubmit,
  onCancel,
}: {
  item: InventoryItem | null;
  busy: boolean;
  error: string | null;
  onSubmit: (input: InventoryInput, image: File | null, serialTouched: boolean) => void;
  onCancel: () => void;
}) {
  const [values, setValues] = useState<InventoryInput>({
    name: item?.name ?? "",
    description: item?.description ?? "",
    brand: item?.brand ?? "",
    model: item?.model ?? "",
    upc: item?.upc ?? "",
    serial: "",
    purchase_date: item?.purchase_date ?? "",
    category: item?.category ?? "",
    opt_in: item?.opt_in ?? false,
  });
  const [image, setImage] = useState<File | null>(null);
  const [serialTouched, setSerialTouched] = useState(false);

  function field(name: keyof InventoryInput, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) {
    return (
      <label className="block text-sm font-medium">
        {label}
        <input
          name={name}
          value={(values[name] as string | null) ?? ""}
          onChange={(e) => {
            if (name === "serial") setSerialTouched(true);
            setValues({ ...values, [name]: e.target.value });
          }}
          className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal"
          {...props}
        />
      </label>
    );
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        const clean = (value: string | null) => (value && value.trim() ? value.trim() : null);
        onSubmit(
          {
            ...values,
            name: values.name.trim(),
            description: values.description.trim(),
            brand: clean(values.brand),
            model: clean(values.model),
            upc: clean(values.upc),
            serial: clean(values.serial),
            purchase_date: clean(values.purchase_date),
            category: clean(values.category),
          },
          image,
          serialTouched,
        );
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {field("name", "Name (required)", { required: true, maxLength: 120 })}
        {field("brand", "Brand", { maxLength: 120 })}
        {field("model", "Model number", { maxLength: 120 })}
        {field("upc", "UPC", { maxLength: 32, inputMode: "numeric" })}
        {field("serial", item?.has_serial ? `Serial (stored privately: ${item.serial_masked}); type to replace` : "Serial (optional, private)", {
          maxLength: 120,
          autoComplete: "off",
        })}
        {field("purchase_date", "Purchase date", { type: "date" })}
        {field("category", "Category", { maxLength: 120 })}
        <label className="block text-sm font-medium">
          Photo (optional)
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setImage(e.target.files?.[0] ?? null)} className="mt-1 block w-full text-sm font-normal" />
        </label>
      </div>
      <label className="block text-sm font-medium">
        Description
        <textarea
          value={values.description}
          maxLength={500}
          onChange={(e) => setValues({ ...values, description: e.target.value })}
          className="mt-1 w-full rounded-md border border-ink-200 px-3 py-2 font-normal"
          rows={2}
        />
      </label>
      <label className="flex items-start gap-3 rounded-md border border-ink-100 bg-paper p-3 text-sm">
        <input type="checkbox" checked={values.opt_in} onChange={(e) => setValues({ ...values, opt_in: e.target.checked })} className="mt-1" />
        <span>
          <span className="font-medium">Alert me about new or revised recalls for this item.</span>
          <span className="block text-ink-600">Opted-in items are added to a private matching index. Turn off at any time.</span>
        </span>
      </label>
      {error ? <p role="alert" className="text-sm text-warn-800">{error}</p> : null}
      <div className="flex justify-end gap-3">
        <button type="button" onClick={onCancel} className="rounded-md border border-ink-200 px-4 py-2">Cancel</button>
        <button type="submit" disabled={busy} className="rounded-md bg-ink-900 px-4 py-2 font-medium text-white disabled:opacity-60">
          {busy ? "Saving…" : item ? "Save changes" : "Add item"}
        </button>
      </div>
    </form>
  );
}
