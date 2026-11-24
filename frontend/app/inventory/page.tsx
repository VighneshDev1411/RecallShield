import type { Metadata } from "next";
import { InventoryManager } from "@/components/InventoryManager";

export const metadata: Metadata = { title: "Inventory" };

export default function InventoryPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Your inventory</h1>
      <InventoryManager />
    </div>
  );
}
