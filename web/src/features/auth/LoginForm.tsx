"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, fieldDescribedBy, Input } from "@/components/ui/form-controls";
import { PasswordInput } from "@/components/ui/password-input";
import { apiFetch } from "@/lib/api";
import { messageFor } from "@/lib/errors";
import type { Me } from "@/lib/types";

const loginSchema = z.object({
  email: z.string().trim().min(1, "Enter your email").regex(/^[^@\s]+@[^@\s]+$/, "Enter a valid email"),
  password: z.string().min(1, "Enter your password"),
});

type LoginValues = z.infer<typeof loginSchema>;

interface LoginFormProps {
  defaultEmail?: string;
  onSuccess: (me: Me) => void;
  idPrefix?: string;
}

/** Email + password sign-in; the API sets an httpOnly session cookie (client "web"). */
export function LoginForm({ defaultEmail = "", onSuccess, idPrefix = "login" }: LoginFormProps) {
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: defaultEmail, password: "" },
  });

  const onSubmit = handleSubmit(async (values) => {
    try {
      const me = await apiFetch<Me>("/auth/login", {
        method: "POST",
        body: { email: values.email, password: values.password, client: "web" },
        quiet401: true,
      });
      onSuccess(me);
    } catch (err) {
      setError("root", { message: messageFor(err) });
    }
  });

  const emailId = `${idPrefix}-email`;
  const passwordId = `${idPrefix}-password`;
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <Field id={emailId} label="Email" error={errors.email?.message} required>
        <Input
          id={emailId}
          type="email"
          autoComplete="username"
          aria-invalid={Boolean(errors.email)}
          aria-describedby={fieldDescribedBy(emailId, errors.email?.message)}
          {...register("email")}
        />
      </Field>
      <Field id={passwordId} label="Password" error={errors.password?.message} required>
        <PasswordInput
          id={passwordId}
          autoComplete="current-password"
          aria-invalid={Boolean(errors.password)}
          aria-describedby={fieldDescribedBy(passwordId, errors.password?.message)}
          {...register("password")}
        />
      </Field>
      {errors.root?.message ? (
        <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
          {errors.root.message}
        </p>
      ) : null}
      <Button type="submit" disabled={isSubmitting}>
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
