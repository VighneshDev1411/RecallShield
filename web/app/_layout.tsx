import { DarkTheme, DefaultTheme, ThemeProvider } from "expo-router";
import { Stack } from "expo-router/stack";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { AlertToast } from "@/components/AlertToast";
import { WebShell } from "@/components/WebShell";
import { SearchProvider } from "@/lib/search";
import { SessionProvider } from "@/lib/session";
import { useTheme } from "@/lib/theme";

export default function RootLayout() {
  const theme = useTheme();
  const base = theme.dark ? DarkTheme : DefaultTheme;
  const navigationTheme = {
    ...base,
    colors: {
      ...base.colors,
      background: theme.colors.bg,
      card: theme.colors.surface,
      text: theme.colors.ink,
      border: theme.colors.hairline,
      primary: theme.colors.ink,
    },
  };
  const title = (name: string) => `${name} · RecallShield`;
  const dialog = { presentation: "transparentModal" as const, animation: "fade" as const, contentStyle: { backgroundColor: "transparent" } };
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SessionProvider>
        <SearchProvider>
          <ThemeProvider value={navigationTheme}>
            <WebShell>
              <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: theme.colors.bg } }}>
                <Stack.Screen name="(tabs)" />
                <Stack.Screen name="results" options={{ title: title("Results") }} />
                <Stack.Screen name="recall/[id]" options={{ title: title("Recall notice") }} />
                <Stack.Screen name="why/[productId]" options={{ ...dialog, title: title("Why this matched") }} />
                <Stack.Screen name="login" options={{ ...dialog, title: title("Sign in") }} />
                <Stack.Screen name="item/new" options={{ ...dialog, title: title("Add an item") }} />
                <Stack.Screen name="item/[id]" options={{ ...dialog, title: title("Item") }} />
                <Stack.Screen name="research" options={{ title: title("Research") }} />
              </Stack>
              <AlertToast />
            </WebShell>
          </ThemeProvider>
        </SearchProvider>
      </SessionProvider>
    </GestureHandlerRootView>
  );
}
