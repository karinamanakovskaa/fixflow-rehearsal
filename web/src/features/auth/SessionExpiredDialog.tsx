"use client";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { useSession } from "@/providers/session";

import { LoginForm } from "./LoginForm";

/**
 * AUTH-04: when the session ends while the user works, sign in again in a dialog on top
 * of the current page. The page stays mounted, so typed text (a message, a new request)
 * is kept; after signing in the user just presses "Send" again.
 */
export function SessionExpiredDialog() {
  const { sessionExpired, me, signedIn, logout } = useSession();
  if (!sessionExpired) return null;
  return (
    <Dialog open>
      <DialogContent hideClose onEscapeKeyDown={(e) => e.preventDefault()} onInteractOutside={(e) => e.preventDefault()}>
        <DialogTitle>Your session has ended</DialogTitle>
        <DialogDescription>
          Sign in again to continue. What you have typed on this page is kept; send it again after
          signing in.
        </DialogDescription>
        <LoginForm idPrefix="relogin" defaultEmail={me?.user.email ?? ""} onSuccess={signedIn} />
        <Button variant="link" className="justify-start px-0" onClick={() => void logout()}>
          Sign out and go to the sign-in page (unsaved text is lost)
        </Button>
      </DialogContent>
    </Dialog>
  );
}
