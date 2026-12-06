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

export function confirmAction(options: { title: string; message?: string }): Promise<boolean> {
  return Promise.resolve(Boolean(browser().confirm?.(joinMessage(options.title, options.message))));
}

export function notify(title: string, message?: string): void {
  browser().alert?.(joinMessage(title, message));
}
