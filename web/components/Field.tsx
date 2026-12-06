import { useState, type Ref } from "react";
import { StyleSheet, TextInput, View, type TextInputInstance, type TextInputProps } from "react-native";
import { radius, space, type as typography, useTheme } from "@/lib/theme";
import { Icon, type IconName } from "./Icon";
import { Clickable } from "./Clickable";
import { Text } from "./Text";

type Props = TextInputProps & {
  label: string;
  hint?: string;
  icon?: IconName;
  mono?: boolean;
  onClear?: () => void;
  ref?: Ref<TextInputInstance>;
};

export function Field({ label, hint, icon, mono, onClear, style, multiline, ref, ...rest }: Props) {
  const { colors } = useTheme();
  const [focused, setFocused] = useState(false);
  return (
    <View style={styles.wrap}>
      <View
        style={[
          styles.box,
          {
            backgroundColor: colors.surface,
            borderColor: focused ? colors.ink : colors.hairline,
            borderWidth: focused ? 1.5 : 1,
            minHeight: multiline ? 104 : 62,
          },
        ]}
      >
        {icon ? (
          <View style={styles.icon}>
            <Icon name={icon} size={18} color={colors.inkMuted} />
          </View>
        ) : null}
        <View style={styles.inner}>
          <Text variant="micro" tint="muted" style={styles.label}>
            {label.toUpperCase()}
          </Text>
          <TextInput
            ref={ref}
            {...rest}
            multiline={multiline}
            accessibilityLabel={label}
            placeholderTextColor={colors.inkMuted}
            onFocus={(event) => {
              setFocused(true);
              rest.onFocus?.(event);
            }}
            onBlur={(event) => {
              setFocused(false);
              rest.onBlur?.(event);
            }}
            style={[
              mono ? typography.mono : typography.body,
              styles.input,
              { color: colors.ink, minHeight: multiline ? 64 : undefined },
              style,
            ]}
          />
        </View>
        {onClear && rest.value ? (
          <Clickable onPress={onClear} accessibilityLabel={`Clear ${label}`} style={styles.clear} hitSlop={10}>
            <Icon name="close-circle" size={18} color={colors.inkMuted} />
          </Clickable>
        ) : null}
      </View>
      {hint ? (
        <Text variant="caption" tint="muted" style={styles.hint}>
          {hint}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 6 },
  box: {
    flexDirection: "row",
    alignItems: "flex-start",
    borderRadius: radius.md,
    paddingHorizontal: space.lg,
    paddingTop: 10,
    paddingBottom: 10,
  },
  icon: { paddingTop: 14, paddingRight: space.md },
  inner: { flex: 1 },
  label: { marginBottom: 2 },
  input: { paddingVertical: 2, textAlignVertical: "top" },
  clear: { paddingTop: 14, paddingLeft: space.sm },
  hint: { paddingHorizontal: space.xs },
});
