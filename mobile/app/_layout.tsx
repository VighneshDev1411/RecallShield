import { DarkTheme, DefaultTheme, ThemeProvider } from "expo-router";
import { Stack } from "expo-router/stack";
import { StatusBar } from "expo-status-bar";
import { GestureHandlerRootView } from "react-native-gesture-handler";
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
  const sheet = {
    presentation: "formSheet" as const,
    sheetGrabberVisible: true,
    sheetCornerRadius: 28,
    contentStyle: { backgroundColor: theme.colors.bg },
  };
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SessionProvider>
        <SearchProvider>
          <ThemeProvider value={navigationTheme}>
            <StatusBar style={theme.dark ? "light" : "dark"} />
            <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: theme.colors.bg } }}>
              <Stack.Screen name="(tabs)" />
              <Stack.Screen name="results" />
              <Stack.Screen
                name="recall/[id]"
                options={{
                  headerShown: true,
                  headerTransparent: true,
                  title: "",
                  headerBackButtonDisplayMode: "minimal",
                  headerTintColor: theme.colors.ink,
                }}
              />
              <Stack.Screen name="why/[productId]" options={{ ...sheet, sheetAllowedDetents: [0.65, 1] }} />
              <Stack.Screen name="login" options={{ ...sheet, sheetAllowedDetents: [0.72, 1] }} />
              <Stack.Screen name="item/new" options={{ presentation: "modal", contentStyle: { backgroundColor: theme.colors.bg } }} />
              <Stack.Screen name="item/[id]" options={{ presentation: "modal", contentStyle: { backgroundColor: theme.colors.bg } }} />
              <Stack.Screen
                name="research"
                options={{
                  headerShown: true,
                  title: "Research",
                  headerLargeTitle: true,
                  headerTransparent: true,
                  headerBlurEffect: theme.dark ? "systemChromeMaterialDark" : "systemChromeMaterialLight",
                  headerBackButtonDisplayMode: "minimal",
                  headerTintColor: theme.colors.ink,
                  headerShadowVisible: false,
                }}
              />
            </Stack>
          </ThemeProvider>
        </SearchProvider>
      </SessionProvider>
    </GestureHandlerRootView>
  );
}
