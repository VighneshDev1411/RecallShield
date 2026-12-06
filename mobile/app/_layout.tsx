import { DarkTheme, DefaultTheme, ThemeProvider } from "expo-router";
import { Stack } from "expo-router/stack";
import { StatusBar } from "expo-status-bar";
import { Platform } from "react-native";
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
  const web = Platform.OS === "web";
  const title = (name: string) => (web ? `${name} · RecallShield` : name);
  const sheet = web
    ? { presentation: "transparentModal" as const, animation: "fade" as const, contentStyle: { backgroundColor: "transparent" } }
    : {
        presentation: "formSheet" as const,
        sheetGrabberVisible: true,
        sheetCornerRadius: 28,
        contentStyle: { backgroundColor: theme.colors.bg },
      };
  const modal = web ? sheet : { presentation: "modal" as const, contentStyle: { backgroundColor: theme.colors.bg } };
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SessionProvider>
        <SearchProvider>
          <ThemeProvider value={navigationTheme}>
            <StatusBar style={theme.dark ? "light" : "dark"} />
            <WebShell>
              <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: theme.colors.bg } }}>
                <Stack.Screen name="(tabs)" />
                <Stack.Screen name="results" options={{ title: title("Results") }} />
                <Stack.Screen name="recall/[id]" options={{ title: title("Recall notice") }} />
                <Stack.Screen name="why/[productId]" options={{ ...sheet, title: title("Why this matched"), ...(web ? {} : { sheetAllowedDetents: [0.65, 1] }) }} />
                <Stack.Screen name="login" options={{ ...sheet, title: title("Sign in"), ...(web ? {} : { sheetAllowedDetents: [0.72, 1] }) }} />
                <Stack.Screen name="item/new" options={{ ...modal, title: title("Add an item") }} />
                <Stack.Screen name="item/[id]" options={{ ...modal, title: title("Item") }} />
                <Stack.Screen
                  name="research"
                  options={
                    web
                      ? { title: title("Research") }
                      : {
                          headerShown: true,
                          title: "Research",
                          headerLargeTitle: true,
                          headerTransparent: true,
                          headerBlurEffect: theme.dark ? "systemChromeMaterialDark" : "systemChromeMaterialLight",
                          headerBackButtonDisplayMode: "minimal",
                          headerTintColor: theme.colors.ink,
                          headerShadowVisible: false,
                        }
                  }
                />
              </Stack>
              <AlertToast />
            </WebShell>
          </ThemeProvider>
        </SearchProvider>
      </SessionProvider>
    </GestureHandlerRootView>
  );
}
