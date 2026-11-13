/**
 * Form validation. The rules repeat the server's (backend/app/schemas) so the user sees
 * problems before sending; the server checks everything again (REQ-02).
 */
import { z } from "zod";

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
    preferred_start_at: z.string(),
    preferred_end_at: z.string(),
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
