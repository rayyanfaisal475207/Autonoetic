import Link from "next/link";

import { LogoMark } from "@/components/brand/logo";
import { buttonVariants } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main id="content" className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-4 px-4 text-center">
      <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-primary-soft">
        <LogoMark className="size-8 text-primary" />
      </span>
      <h1 className="text-h1">Page not found</h1>
      <p className="text-sm text-muted-foreground">This page doesn&apos;t exist or isn&apos;t available to you.</p>
      <Link className={buttonVariants({ variant: "default" })} href="/">
        Go home
      </Link>
    </main>
  );
}
