import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** Client command id (UUID v4) for retry-safe commands. */
export function newCommandId(): string {
  return crypto.randomUUID();
}
