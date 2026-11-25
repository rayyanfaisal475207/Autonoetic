import Link from "next/link";

export default function NotFound() {
  return (
    <main id="content" className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-3 px-4">
      <h1 className="text-2xl font-semibold tracking-tight">Page not found</h1>
      <p className="text-sm text-muted-foreground">This page doesn&apos;t exist or isn&apos;t available to you.</p>
      <Link className="text-sm underline underline-offset-4" href="/">
        Go to Autonoetic
      </Link>
    </main>
  );
}
