import { useState, type ReactNode } from "react";
import { Pressable, type PressableProps, type StyleProp, type ViewStyle } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from "react-native-reanimated";

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

const SPRING = { damping: 18, stiffness: 320, mass: 0.6 };

const HOVER = { opacity: 0.86, cursor: "pointer" } as unknown as ViewStyle;

export type ClickableProps = Omit<PressableProps, "style" | "children"> & {
  style?: StyleProp<ViewStyle>;
  children?: ReactNode;
  scaleTo?: number;
};

export function Clickable({ style, children, scaleTo = 0.97, onPressIn, onPressOut, disabled, ...rest }: ClickableProps) {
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
      onHoverIn={(event) => {
        setHovered(true);
        rest.onHoverIn?.(event);
      }}
      onHoverOut={(event) => {
        setHovered(false);
        rest.onHoverOut?.(event);
      }}
      style={[style, animated, disabled ? { opacity: 0.45 } : null, hovered && !disabled ? HOVER : null]}
    >
      {children}
    </AnimatedPressable>
  );
}
