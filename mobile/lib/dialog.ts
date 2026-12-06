import { Alert, Platform } from "react-native";

type BrowserDialogs = {
  confirm?: (message?: string) => boolean;
  prompt?: (message?: string, defaultValue?: string) => string | null;
  alert?: (message?: string) => void;
};

function browser(): BrowserDialogs {
  return (globalThis as unknown as BrowserDialogs) ?? {};
}

export function joinMessage(title: string, message?: string): string {
  return message ? `${title}\n\n${message}` : title;
}

export function confirmAction(options: {
  title: string;
  message?: string;
  confirmLabel: string;
  destructive?: boolean;
}): Promise<boolean> {
  if (Platform.OS === "web") {
    return Promise.resolve(Boolean(browser().confirm?.(joinMessage(options.title, options.message))));
  }
  return new Promise((resolve) => {
    Alert.alert(
      options.title,
      options.message,
      [
        { text: "Cancel", style: "cancel", onPress: () => resolve(false) },
        { text: options.confirmLabel, style: options.destructive ? "destructive" : "default", onPress: () => resolve(true) },
      ],
      { cancelable: true, onDismiss: () => resolve(false) },
    );
  });
}

export function promptText(options: { title: string; message?: string; defaultValue?: string }): Promise<string | null> {
  if (Platform.OS === "web") {
    const value = browser().prompt?.(joinMessage(options.title, options.message), options.defaultValue);
    return Promise.resolve(value ?? null);
  }
  return new Promise((resolve) => {
    Alert.prompt(
      options.title,
      options.message,
      [
        { text: "Cancel", style: "cancel", onPress: () => resolve(null) },
        { text: "Save", onPress: (value?: string) => resolve(value ?? null) },
      ],
      "plain-text",
      options.defaultValue,
      "url",
    );
  });
}

export function notify(title: string, message?: string): void {
  if (Platform.OS === "web") {
    browser().alert?.(joinMessage(title, message));
    return;
  }
  Alert.alert(title, message);
}
