import type { ReactNode } from "react";

export type ModalFrameProps = { children: ReactNode; height?: number; width?: number; showClose?: boolean };

export function ModalFrame({ children }: ModalFrameProps) {
  return <>{children}</>;
}
