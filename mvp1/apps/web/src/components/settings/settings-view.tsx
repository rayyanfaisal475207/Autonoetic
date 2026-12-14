import type { ReactNode } from "react";

import { ConsentsPanel } from "@/components/settings/consents-panel";
import { ProfileForm } from "@/components/settings/profile-form";
import { SessionsPanel } from "@/components/settings/sessions-panel";
import { SignInMethodsPanel } from "@/components/settings/sign-in-methods-panel";
import { TrustPanel } from "@/components/settings/trust-panel";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

function Section({ id, title, description, children }: { id: string; title: string; description: string; children: ReactNode }) {
  return (
    <Card id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20">
      <CardHeader>
        <CardTitle id={`${id}-title`}>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

/** Account pages: they keep working while the product terms are withdrawn. */
export function SettingsView() {
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Jump to <a className="underline underline-offset-4" href="#profile">Profile</a>,{" "}
          <a className="underline underline-offset-4" href="#sign-in-methods">Sign-in methods</a>,{" "}
          <a className="underline underline-offset-4" href="#sessions">Sessions</a>,{" "}
          <a className="underline underline-offset-4" href="#consents">Consents</a> or{" "}
          <a className="underline underline-offset-4" href="#trust">Explanation trust</a>.
        </p>
      </div>
      <Section id="profile" title="Profile" description="How Autonoetic addresses you and when it may interrupt you.">
        <ProfileForm />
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
        id="trust"
        title="Explanation trust"
        description="How convincing you found Autonoetic's explanations, from your Yes, Partly and No answers to “Was this convincing?”. Trust is (convincing + half of partly + 1) ÷ (ratings + 2), so it starts at 50%. It is a measurement only: it never changes answers, retrieval or suggestions."
      >
        <TrustPanel />
      </Section>
    </div>
  );
}
