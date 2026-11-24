import type { Metadata } from "next";
import { NotificationsInbox } from "@/components/NotificationsInbox";

export const metadata: Metadata = { title: "Alerts" };

export default function NotificationsPage() {
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Recall alerts</h1>
      <NotificationsInbox />
    </div>
  );
}
