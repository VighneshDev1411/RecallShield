import DateTimePicker from "@react-native-community/datetimepicker";
import { toIsoDate } from "@/lib/format";
import { useTheme } from "@/lib/theme";

export type DateInputProps = {
  value: string | null;
  onChange: (isoDate: string) => void;
  label: string;
};

export function DateInput({ value, onChange }: DateInputProps) {
  const { colors } = useTheme();
  return (
    <DateTimePicker
      value={value ? new Date(`${value}T12:00:00`) : new Date()}
      mode="date"
      display="inline"
      maximumDate={new Date()}
      accentColor={colors.ink}
      onChange={(_, date) => {
        if (date) onChange(toIsoDate(date));
      }}
    />
  );
}
