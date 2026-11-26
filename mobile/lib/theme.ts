import { useColorScheme } from "react-native";

export type Palette = {
  bg: string;
  surface: string;
  surfaceAlt: string;
  surfacePressed: string;
  ink: string;
  inkSoft: string;
  inkMuted: string;
  hairline: string;
  primary: string;
  onPrimary: string;
  accent: string;
  accentSoft: string;
  success: string;
  successSoft: string;
  shadow: string;
  overlay: string;
};

const light: Palette = {
  bg: "#F7F7F5",
  surface: "#FFFFFF",
  surfaceAlt: "#F0F0EC",
  surfacePressed: "#E9E9E4",
  ink: "#141414",
  inkSoft: "#5C5C59",
  inkMuted: "#8F8F8A",
  hairline: "#E7E7E2",
  primary: "#141414",
  onPrimary: "#FFFFFF",
  accent: "#E0464F",
  accentSoft: "#FDEDEE",
  success: "#1F7A4D",
  successSoft: "#E7F5EE",
  shadow: "#000000",
  overlay: "rgba(20,20,20,0.45)",
};

const dark: Palette = {
  bg: "#0E0E0E",
  surface: "#1A1A1A",
  surfaceAlt: "#232322",
  surfacePressed: "#2C2C2B",
  ink: "#F4F4F1",
  inkSoft: "#B4B4AF",
  inkMuted: "#7D7D79",
  hairline: "#2A2A29",
  primary: "#F4F4F1",
  onPrimary: "#111111",
  accent: "#FF6B72",
  accentSoft: "#3A1C1E",
  success: "#4CC38A",
  successSoft: "#14291F",
  shadow: "#000000",
  overlay: "rgba(0,0,0,0.6)",
};

export type Tone = { fg: string; bg: string; border: string };

export type StatusTones = Record<"matched" | "verify" | "conflict" | "weak", Tone>;

const lightTones: StatusTones = {
  matched: { fg: "#B3261E", bg: "#FDECEA", border: "#F6C9C4" },
  verify: { fg: "#8A5300", bg: "#FFF4DC", border: "#F5DFA9" },
  conflict: { fg: "#3E4A5C", bg: "#EEF1F6", border: "#D5DCE7" },
  weak: { fg: "#6B6B67", bg: "#F1F1EE", border: "#E2E2DD" },
};

const darkTones: StatusTones = {
  matched: { fg: "#FF8A80", bg: "#3A1714", border: "#5A2420" },
  verify: { fg: "#F5C76B", bg: "#33270E", border: "#4D3A14" },
  conflict: { fg: "#AEBBD0", bg: "#1E232C", border: "#2E3644" },
  weak: { fg: "#A3A39E", bg: "#232322", border: "#30302E" },
};

export const radius = { sm: 10, md: 16, lg: 22, xl: 28, pill: 999 } as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 20, xxl: 24, xxxl: 32 } as const;

export const type = {
  display: { fontSize: 34, lineHeight: 40, fontWeight: "800", letterSpacing: -0.9 },
  title: { fontSize: 24, lineHeight: 30, fontWeight: "700", letterSpacing: -0.5 },
  heading: { fontSize: 19, lineHeight: 24, fontWeight: "700", letterSpacing: -0.3 },
  headline: { fontSize: 16, lineHeight: 21, fontWeight: "600", letterSpacing: -0.2 },
  body: { fontSize: 16, lineHeight: 23, fontWeight: "400", letterSpacing: -0.1 },
  callout: { fontSize: 15, lineHeight: 21, fontWeight: "400", letterSpacing: -0.1 },
  caption: { fontSize: 13, lineHeight: 18, fontWeight: "500", letterSpacing: 0 },
  micro: { fontSize: 11, lineHeight: 14, fontWeight: "600", letterSpacing: 0.4 },
  mono: { fontSize: 14, lineHeight: 19, fontWeight: "500", fontFamily: "Menlo" },
} as const;

export type TypeVariant = keyof typeof type;

export type Theme = {
  dark: boolean;
  colors: Palette;
  tones: StatusTones;
  shadow: {
    shadowColor: string;
    shadowOpacity: number;
    shadowRadius: number;
    shadowOffset: { width: number; height: number };
  };
  shadowSoft: {
    shadowColor: string;
    shadowOpacity: number;
    shadowRadius: number;
    shadowOffset: { width: number; height: number };
  };
};

export function buildTheme(dark: boolean): Theme {
  const colors = dark ? palette.dark : palette.light;
  return {
    dark,
    colors,
    tones: dark ? darkTones : lightTones,
    shadow: {
      shadowColor: colors.shadow,
      shadowOpacity: dark ? 0.5 : 0.08,
      shadowRadius: 20,
      shadowOffset: { width: 0, height: 10 },
    },
    shadowSoft: {
      shadowColor: colors.shadow,
      shadowOpacity: dark ? 0.35 : 0.05,
      shadowRadius: 10,
      shadowOffset: { width: 0, height: 4 },
    },
  };
}

export const palette = { light, dark };

const lightTheme = buildTheme(false);
const darkTheme = buildTheme(true);

export function useTheme(): Theme {
  return useColorScheme() === "dark" ? darkTheme : lightTheme;
}
