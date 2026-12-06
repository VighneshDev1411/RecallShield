import { createElement, useState } from "react";
import { toIsoDate } from "@/lib/format";
import { radius, space, useTheme } from "@/lib/theme";
import type { DateInputProps } from "./DateInput";

export type { DateInputProps } from "./DateInput";

export function DateInput({ value, onChange, label }: DateInputProps) {
  const { colors } = useTheme();
  const [today] = useState(() => toIsoDate(new Date()));
  return createElement("input", {
    type: "date",
    value: value ?? "",
    max: today,
    "aria-label": label,
    onChange: (event: { target: { value: string } }) => {
      if (event.target.value) onChange(event.target.value);
    },
    style: {
      fontSize: 16,
      fontFamily: "inherit",
      padding: `${space.md}px ${space.lg}px`,
      borderRadius: radius.md,
      border: `1px solid ${colors.hairline}`,
      backgroundColor: colors.surface,
      color: colors.ink,
      colorScheme: "light dark",
      outline: "none",
    },
  });
}
