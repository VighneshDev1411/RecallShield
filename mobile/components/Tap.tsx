import * as Haptics from "expo-haptics";
import { useState, type ReactNode } from "react";
import { Platform, Pressable, type PressableProps, type StyleProp, type ViewStyle } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from "react-native-reanimated";

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

const SPRING = { damping: 18, stiffness: 320, mass: 0.6 };

const WEB = Platform.OS === "web";

const HOVER = { opacity: 0.86, cursor: "pointer" } as unknown as ViewStyle;

export type TapProps = Omit<PressableProps, "style" | "children"> & {
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  scaleTo?: number;
  haptic?: "light" | "medium" | "selection" | "none";
};

export function haptic(kind: "light" | "medium" | "selection" | "success" | "warning" | "none" = "light") {
  if (Platform.OS !== "ios" || kind === "none") return;
  if (kind === "selection") void Haptics.selectionAsync();
  else if (kind === "success") void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
  else if (kind === "warning") void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
  else void Haptics.impactAsync(kind === "medium" ? Haptics.ImpactFeedbackStyle.Medium : Haptics.ImpactFeedbackStyle.Light);
}

export function Tap({ style, children, scaleTo = 0.97, haptic: hapticKind = "light", onPressIn, onPressOut, onPress, disabled, ...rest }: TapProps) {
  const scale = useSharedValue(1);
  const [hovered, setHovered] = useState(false);
  const animated = useAnimatedStyle(() => ({ transform: [{ scale: scale.get() }] }));
  return (
    <AnimatedPressable
      {...rest}
      disabled={disabled}
      accessibilityRole={rest.accessibilityRole ?? "button"}
      accessibilityState={{ disabled: Boolean(disabled), ...rest.accessibilityState }}
      onPressIn={(event) => {
        scale.set(withSpring(scaleTo, SPRING));
        onPressIn?.(event);
      }}
      onPressOut={(event) => {
        scale.set(withSpring(1, SPRING));
        onPressOut?.(event);
      }}
      onPress={(event) => {
        haptic(hapticKind);
        onPress?.(event);
      }}
      onHoverIn={(event) => {
        if (WEB) setHovered(true);
        rest.onHoverIn?.(event);
      }}
      onHoverOut={(event) => {
        if (WEB) setHovered(false);
        rest.onHoverOut?.(event);
      }}
      style={[style, animated, disabled ? { opacity: 0.45 } : null, hovered && !disabled ? HOVER : null]}
    >
      {children}
    </AnimatedPressable>
  );
}
