import {
  Brain,
  Database,
  FileText,
  Gauge,
  History,
  KeyRound,
  Laptop,
  Mail,
  Palette,
  ShieldCheck,
  Trash2,
  UserRound,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { ActivityPanel } from "@/components/settings/activity-panel";
import { AppearancePanel } from "@/components/settings/appearance-panel";
import { ConsentsPanel } from "@/components/settings/consents-panel";
import { DigestPanel } from "@/components/settings/digest-panel";
import { ProfileForm } from "@/components/settings/profile-form";
import { SessionsPanel } from "@/components/settings/sessions-panel";
import { SignInMethodsPanel } from "@/components/settings/sign-in-methods-panel";
import { TrustPanel } from "@/components/settings/trust-panel";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { cn } from "@/lib/utils";

const SECTIONS: { id: string; label: string; icon: LucideIcon }[] = [
  { id: "profile", label: "Profile", icon: UserRound },
  { id: "digest", label: "Email digest", icon: Mail },
  { id: "sign-in-methods", label: "Sign-in methods", icon: KeyRound },
  { id: "sessions", label: "Sessions", icon: Laptop },
  { id: "consents", label: "Consents", icon: ShieldCheck },
  { id: "activity", label: "Activity", icon: History },
  { id: "trust", label: "Explanation trust", icon: Gauge },
  { id: "appearance", label: "Appearance", icon: Palette },
  { id: "data", label: "Data and deletion", icon: Trash2 },
];

function Section({
  id,
  title,
  description,
  children,
  danger = false,
}: {
  id: string;
  title: string;
  description: string;
  children: ReactNode;
  danger?: boolean;
}) {
  return (
    <Card id={id} aria-labelledby={`${id}-title`} className={cn("scroll-mt-20", danger && "border-destructive/30")}>
      <CardHeader>
        <CardTitle id={`${id}-title`}>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

/** Where each kind of data is deleted; every deletion is verified in every store. */
const DELETE_PLACES: { href: string; label: string; what: string; icon: LucideIcon }[] = [
  { href: "/documents", label: "Documents", what: "Delete a file and all its versions. Documents shows when the deletion is verified.", icon: FileText },
  { href: "/memory", label: "Memory", what: "Delete a fact; it won't be learned again from the same evidence.", icon: Brain },
  { href: "/people", label: "People", what: "Delete a person and everything cited about them.", icon: Users },
  { href: "/sources", label: "Sources", what: "Delete everything a source brought in, or disconnect it.", icon: Database },
];

/** Account pages: they keep working while the product terms aren't accepted. */
export function SettingsView() {
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Settings" description="Your profile, how you sign in, what you agreed to, and how Autonoetic looks." />
      <div className="grid gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:items-start">
        <nav aria-label="Settings sections" className="lg:sticky lg:top-20">
          <ul className="flex gap-1 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible lg:pb-0">
            {SECTIONS.map((s) => (
              <li key={s.id} className="shrink-0">
                <a
                  href={`#${s.id}`}
                  className="flex items-center gap-2 rounded-md px-3 py-2 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                >
                  <s.icon aria-hidden className="size-4" />
                  {s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex min-w-0 flex-col gap-6">
          <Section id="profile" title="Profile" description="How Autonoetic addresses you and when it may interrupt you.">
            <ProfileForm />
          </Section>
          <Section
            id="digest"
            title="Email digest"
            description="An optional daily email of your new insights, sent only to you."
          >
            <DigestPanel />
          </Section>
          <Section
            id="sign-in-methods"
            title="Sign-in methods"
            description="How you sign in: your password and a linked Google account."
          >
            <SignInMethodsPanel />
          </Section>
          <Section id="sessions" title="Sessions" description="Where you are signed in. Sign out anywhere you don't recognise.">
            <SessionsPanel />
          </Section>
          <Section
            id="consents"
            title="Consents"
            description="Every consent you gave, with its version. Withdrawing takes effect at once."
          >
            <ConsentsPanel />
          </Section>
          <Section
            id="activity"
            title="Activity"
            description="What you did, and what Autonoetic did for you: uploads, connections, consents, corrections and deletions. Sign-ins and other security records are kept but not listed."
          >
            <ActivityPanel />
          </Section>
          <Section
            id="trust"
            title="Explanation trust"
            description="How convincing you found Autonoetic's explanations, from your Yes, Partly and No answers to “Was this convincing?”. Trust is (convincing + half of partly + 1) ÷ (ratings + 2), so it starts at 50%. It is a measurement only: it never changes answers, retrieval or suggestions."
          >
            <TrustPanel />
          </Section>
          <Section id="appearance" title="Appearance" description="Light, dark, or the same as your operating system.">
            <AppearancePanel />
          </Section>
          <Section
            id="data"
            title="Data and deletion"
            description="Delete data on the screen where it lives. Autonoetic checks every place it keeps data before it marks a deletion done."
            danger
          >
            <ul className="grid gap-3 sm:grid-cols-2">
              {DELETE_PLACES.map((p) => (
                <li key={p.href}>
                  <Link
                    href={p.href}
                    className="flex h-full flex-col gap-1.5 rounded-lg border bg-card p-4 transition-colors hover:border-primary/40 hover:bg-muted/40"
                  >
                    <span className="flex items-center gap-2 text-sm font-medium text-foreground">
                      <p.icon aria-hidden className="size-4 text-muted-foreground" />
                      {p.label}
                    </span>
                    <span className="text-caption text-muted-foreground">{p.what}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Section>
        </div>
      </div>
    </div>
  );
}
