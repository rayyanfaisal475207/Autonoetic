"use client";

import Link from "next/link";

import { LogoMark } from "@/components/brand/logo";
import { Button, buttonVariants } from "@/components/ui/button";

/** A page that failed to render: one sentence, Retry, and a way home (plan §7.15). */
export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main id="content" className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-4 px-4 text-center">
      <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-state-conflict-soft">
        <LogoMark className="size-8 text-state-conflict" />
      </span>
      <h1 className="text-h1">Something went wrong</h1>
      <p role="alert" className="text-sm text-muted-foreground">
        This page couldn&apos;t be shown. Your data is safe; try again.
      </p>
      <div className="flex gap-2">
        <Button onClick={reset}>Retry</Button>
        <Link className={buttonVariants({ variant: "outline" })} href="/">
          Go home
        </Link>
      </div>
    </main>
  );
}
