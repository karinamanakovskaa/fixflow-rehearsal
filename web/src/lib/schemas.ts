/**
 * Form validation. The rules repeat the server's (backend/app/schemas) so the user sees
 * problems before sending; the server checks everything again (REQ-02).
 */
import { z } from "zod";

import { parseSomToTyiyn } from "./money";

export const TITLE_MIN = 5;
export const TITLE_MAX = 120;
export const DESCRIPTION_MIN = 20;
export const DESCRIPTION_MAX = 3000;
export const MAX_REQUEST_PHOTOS = 3;
export const MAX_PHOTO_BYTES = 10 * 1024 * 1024;
export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"] as const;
export const NOTE_MAX = 5000;
export const REASON_MIN = 3;
export const REASON_MAX = 1000;

/** A complete wall-clock date-time from `DateTimeField` ("2026-11-25T09:30"); while the
 *  typed text is incomplete or invalid the field holds that text, which fails here. */
export const LOCAL_DATE_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;
export const LOCAL_DATE_TIME_OR_EMPTY = /^$|^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;
export const LOCAL_DATE_TIME_MESSAGE = "Enter a valid date (dd.mm.yy) and time (HH:MM)";
export const COMMENT_MAX = 1000;

/** Problem with one chosen photo, or null if it may be uploaded. */
export function photoProblem(file: File): string | null {
  if (!(PHOTO_TYPES as readonly string[]).includes(file.type)) {
    return `${file.name}: only JPEG, PNG or WebP images are allowed`;
  }
  if (file.size > MAX_PHOTO_BYTES) return `${file.name}: the file is larger than 10 MB`;
  return null;
}

export const newRequestSchema = z
  .object({
    title: z
      .string()
      .trim()
      .min(TITLE_MIN, `Title must be at least ${TITLE_MIN} characters`)
      .max(TITLE_MAX, `Title must be at most ${TITLE_MAX} characters`),
    description: z
      .string()
      .trim()
      .min(DESCRIPTION_MIN, `Description must be at least ${DESCRIPTION_MIN} characters`)
      .max(DESCRIPTION_MAX, `Description must be at most ${DESCRIPTION_MAX} characters`),
    property_id: z.string().min(1, "Choose a property"),
    category_id: z.string().min(1, "Choose a category"),
    asset_id: z.string(),
    priority: z.enum(["LOW", "NORMAL", "HIGH"]),
    preferred_start_at: z.string().regex(LOCAL_DATE_TIME_OR_EMPTY, LOCAL_DATE_TIME_MESSAGE),
    preferred_end_at: z.string().regex(LOCAL_DATE_TIME_OR_EMPTY, LOCAL_DATE_TIME_MESSAGE),
    photos: z
      .array(z.instanceof(File))
      .max(MAX_REQUEST_PHOTOS, `At most ${MAX_REQUEST_PHOTOS} photos`)
      .superRefine((files, ctx) => {
        for (const file of files) {
          const problem = photoProblem(file);
          if (problem) ctx.addIssue({ code: "custom", message: problem });
        }
      }),
  })
  .superRefine((v, ctx) => {
    if (v.preferred_end_at && !v.preferred_start_at) {
      ctx.addIssue({
        code: "custom",
        path: ["preferred_start_at"],
        message: "Give the start of the preferred window too",
      });
    }
    if (v.preferred_start_at && v.preferred_end_at && v.preferred_end_at <= v.preferred_start_at) {
      ctx.addIssue({
        code: "custom",
        path: ["preferred_end_at"],
        message: "The end must be after the start",
      });
    }
  });

export type NewRequestValues = z.infer<typeof newRequestSchema>;

export const noteSchema = z.object({
  body: z
    .string()
    .trim()
    .min(1, "Write a message")
    .max(NOTE_MAX, `A message may be at most ${NOTE_MAX} characters`),
});

export const reasonSchema = z
  .string()
  .trim()
  .min(REASON_MIN, `Give a reason of at least ${REASON_MIN} characters`)
  .max(REASON_MAX, `At most ${REASON_MAX} characters`);

export const ratingSchema = z.object({
  rating: z.number().int().min(1, "Choose 1 to 5 stars").max(5),
  comment: z.string().trim().max(COMMENT_MAX, `At most ${COMMENT_MAX} characters`),
});

// --- Dispatcher workspace (phase 9) ---

const somAmount = (label: string) =>
  z
    .string()
    .trim()
    .min(1, `Enter the ${label}`)
    .refine((v) => parseSomToTyiyn(v) !== null, "Use som with at most 2 decimals, e.g. 1500 or 1500.50");

const wholeNumber = (min: number, max: number, message: string) =>
  z
    .string()
    .trim()
    .regex(/^\d{1,7}$/, message)
    .refine((v) => Number(v) >= min && Number(v) <= max, message);

/** EST-01: labor minutes, hourly rate, material lines; prices are typed in som. */
export const estimateFormSchema = z.object({
  labor_minutes: wholeNumber(0, 100_000, "Whole minutes from 0 to 100000"),
  labor_rate: somAmount("hourly rate"),
  lines: z
    .array(
      z.object({
        /** Kept from the copied version: a line can point at a stock item (EST-01). */
        inventory_item_id: z.string().nullable(),
        description: z.string().trim().min(1, "Describe the item").max(200, "At most 200 characters"),
        quantity: wholeNumber(1, 1_000_000, "A whole number from 1"),
        unit_price: somAmount("price"),
      }),
    )
    .max(100, "At most 100 lines"),
});
export type EstimateFormValues = z.infer<typeof estimateFormSchema>;

export const propertyFormSchema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(200, "At most 200 characters"),
  address: z.string().trim().min(1, "Enter the address").max(500, "At most 500 characters"),
  access_instructions: z.string().trim().max(2000, "At most 2000 characters"),
});
export type PropertyFormValues = z.infer<typeof propertyFormSchema>;

export const assetFormSchema = z.object({
  code: z
    .string()
    .trim()
    .min(1, "Enter a code")
    .max(64, "At most 64 characters")
    .regex(/^[A-Za-z0-9][A-Za-z0-9._\-/]*$/, "Letters, digits and . _ - / only, starting with a letter or digit"),
  name: z.string().trim().min(1, "Enter a name").max(200, "At most 200 characters"),
  asset_type: z.string().trim().min(1, "Enter a type").max(80, "At most 80 characters"),
  serial_number: z.string().trim().max(120, "At most 120 characters"),
  installed_on: z.string(),
  status: z.enum(["ACTIVE", "OUT_OF_SERVICE"]),
  notes: z.string().trim().max(5000, "At most 5000 characters"),
});
export type AssetFormValues = z.infer<typeof assetFormSchema>;

/** Phase 14: "this visit does not suit me" — a new window is required, a comment is optional. */
export const visitRescheduleSchema = z
  .object({
    preferred_start_at: z
      .string()
      .min(1, "Give the start of the time that suits you")
      .regex(LOCAL_DATE_TIME, LOCAL_DATE_TIME_MESSAGE),
    preferred_end_at: z
      .string()
      .min(1, "Give the end of the time that suits you")
      .regex(LOCAL_DATE_TIME, LOCAL_DATE_TIME_MESSAGE),
    comment: z.string().trim().max(COMMENT_MAX, `At most ${COMMENT_MAX} characters`),
  })
  .superRefine((v, ctx) => {
    if (
      LOCAL_DATE_TIME.test(v.preferred_start_at) &&
      LOCAL_DATE_TIME.test(v.preferred_end_at) &&
      v.preferred_end_at <= v.preferred_start_at
    ) {
      ctx.addIssue({ code: "custom", path: ["preferred_end_at"], message: "The end must be after the start" });
    }
  });

export type VisitRescheduleValues = z.infer<typeof visitRescheduleSchema>;
