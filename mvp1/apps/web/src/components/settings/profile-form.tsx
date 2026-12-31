"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api, describeError, type Profile, type ProfileUpdate, queryKeys, unwrap } from "@/lib/api";

const FORMATS = [
  { id: "brief", label: "Brief" },
  { id: "detailed", label: "Detailed" },
  { id: "bullets", label: "Bullet points" },
] as const;
// Mode hints in words (REQ-4.16-02, MVP 3): the daily limits are provisional values the
// server holds (config/notifications), so they are not repeated here.
const NOTIFICATIONS = [
  { id: "off", label: "Off", hint: "No suggestions, reminders or briefings" },
  { id: "minimal", label: "Minimal", hint: "In the app only, the most useful items; never interrupts" },
  { id: "balanced", label: "Balanced", hint: "A few interruptions a day; the rest wait in your feed" },
  { id: "high", label: "High", hint: "More interruptions and insights a day, when they are useful" },
] as const;
// When the user likes to do focused work (M3-05): planning uses it until an observation of
// their own work time is active, and a correction on Observations sets it too (M3-07).
const WORK_TIMES = [
  { id: "morning", label: "Mornings" },
  { id: "afternoon", label: "Afternoons" },
  { id: "evening", label: "Evenings" },
] as const;
type WorkTime = (typeof WORK_TIMES)[number]["id"];
// English only (SDS review): Roman Urdu is no longer offered. A profile that already lists
// it keeps it until the user changes languages.
const LANGUAGES = [{ id: "en", label: "English" }] as const;


function timeZones(current: string): string[] {
  let zones: string[] = [];
  try {
    zones = Intl.supportedValuesOf("timeZone");
  } catch {
    zones = [];
  }
  return zones.includes(current) ? zones : [current, ...zones];
}

type Draft = {
  display_name: string;
  timezone: string;
  preferred_format: string;
  notification_mode: string;
  quiet: boolean;
  quiet_start: string;
  quiet_end: string;
  critical_opt_in: boolean;
  language_prefs: string[];
  work_times: WorkTime[];
};

function draftOf(profile: Profile): Draft {
  return {
    display_name: profile.display_name,
    timezone: profile.timezone,
    preferred_format: profile.preferred_format ?? "",
    notification_mode: profile.notification_mode,
    quiet: profile.quiet_hours != null,
    quiet_start: profile.quiet_hours?.start ?? "22:00",
    quiet_end: profile.quiet_hours?.end ?? "07:00",
    critical_opt_in: profile.critical_opt_in,
    language_prefs: [...profile.language_prefs],
    work_times: [...(profile.preferred_work_times ?? [])],
  };
}

/** Only the fields that changed are sent (PATCH semantics of the API). */
export function changesBetween(before: Draft, after: Draft): ProfileUpdate {
  const changes: ProfileUpdate = {};
  if (after.display_name.trim() !== before.display_name) changes.display_name = after.display_name.trim();
  if (after.timezone !== before.timezone) changes.timezone = after.timezone;
  if (after.preferred_format !== before.preferred_format && after.preferred_format) {
    changes.preferred_format = after.preferred_format as NonNullable<ProfileUpdate["preferred_format"]>;
  }
  if (after.notification_mode !== before.notification_mode) {
    changes.notification_mode = after.notification_mode as NonNullable<ProfileUpdate["notification_mode"]>;
  }
  const quietChanged =
    after.quiet !== before.quiet ||
    (after.quiet && (after.quiet_start !== before.quiet_start || after.quiet_end !== before.quiet_end));
  if (quietChanged) changes.quiet_hours = after.quiet ? { start: after.quiet_start, end: after.quiet_end } : null;
  if (after.critical_opt_in !== before.critical_opt_in) changes.critical_opt_in = after.critical_opt_in;
  if ([...after.language_prefs].sort().join() !== [...before.language_prefs].sort().join()) {
    changes.language_prefs = after.language_prefs;
  }
  if ([...after.work_times].sort().join() !== [...before.work_times].sort().join()) {
    changes.preferred_work_times = after.work_times;
  }
  return changes;
}

function useSaveProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (changes: ProfileUpdate) => unwrap(api().PATCH("/api/v1/profile", { body: changes })),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.profile, updated);
      void queryClient.invalidateQueries({ queryKey: queryKeys.me });
    },
  });
}

function ProfileFields({ profile, save }: { profile: Profile; save: ReturnType<typeof useSaveProfile> }) {
  const initial = useMemo(() => draftOf(profile), [profile]);
  const [draft, setDraft] = useState<Draft>(initial);
  const zones = useMemo(() => timeZones(profile.timezone), [profile.timezone]);
  const changes = changesBetween(initial, draft);
  const dirty = Object.keys(changes).length > 0;
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => {
    save.reset();
    setDraft((d) => ({ ...d, [key]: value }));
  };

  function submit(event: FormEvent) {
    event.preventDefault();
    if (dirty && draft.language_prefs.length > 0 && draft.display_name.trim()) save.mutate(changes);
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-2">
          <Label htmlFor="profile-name">Display name</Label>
          <Input id="profile-name" value={draft.display_name} onChange={(e) => set("display_name", e.target.value)} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="profile-email">Email</Label>
          <Input id="profile-email" value={profile.email} readOnly aria-readonly className="text-muted-foreground" />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="profile-timezone">Time zone</Label>
          <Select
            id="profile-timezone"
            
            value={draft.timezone}
            onChange={(e) => set("timezone", e.target.value)}
          >
            {zones.map((zone) => (
              <option key={zone} value={zone}>
                {zone}
              </option>
            ))}
          </Select>
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="profile-format">Answer format</Label>
          <Select
            id="profile-format"
            
            value={draft.preferred_format}
            onChange={(e) => set("preferred_format", e.target.value)}
          >
            {draft.preferred_format === "" ? <option value="">No preference</option> : null}
            {FORMATS.map((f) => (
              <option key={f.id} value={f.id}>
                {f.label}
              </option>
            ))}
          </Select>
        </div>
      </div>

      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">Suggestions and reminders</legend>
        {NOTIFICATIONS.map((n) => (
          <label key={n.id} className="flex items-start gap-2 text-sm">
            <input
              type="radio"
              name="notification_mode"
              className="mt-0.5 size-4 accent-primary"
              checked={draft.notification_mode === n.id}
              onChange={() => set("notification_mode", n.id)}
            />
            <span>
              {n.label} <span className="text-muted-foreground">— {n.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>

      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-sm font-medium">Quiet hours</legend>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={draft.quiet}
            onChange={(e) => set("quiet", e.target.checked)}
          />
          No notifications during quiet hours
        </label>
        <p className="-mt-1 pl-6 text-small text-muted-foreground">During these hours, items wait or go to your feed.</p>
        {draft.quiet ? (
          <div className="flex flex-wrap items-end gap-4">
            <div className="flex flex-col gap-2">
              <Label htmlFor="quiet-start">From</Label>
              <Input id="quiet-start" type="time" className="w-32" value={draft.quiet_start} onChange={(e) => set("quiet_start", e.target.value)} />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="quiet-end">Until</Label>
              <Input id="quiet-end" type="time" className="w-32" value={draft.quiet_end} onChange={(e) => set("quiet_end", e.target.value)} />
            </div>
          </div>
        ) : null}
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-primary"
            checked={draft.critical_opt_in}
            onChange={(e) => set("critical_opt_in", e.target.checked)}
          />
          Allow critical alerts during quiet hours
        </label>
      </fieldset>

      <fieldset className="flex flex-col gap-2" aria-describedby="work-times-help">
        <legend className="mb-1 text-sm font-medium">When you like to do focused work</legend>
        <div className="flex flex-wrap gap-4">
          {WORK_TIMES.map((w) => (
            <label key={w.id} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={draft.work_times.includes(w.id)}
                onChange={(e) =>
                  set("work_times", e.target.checked ? [...draft.work_times, w.id] : draft.work_times.filter((t) => t !== w.id))
                }
              />
              {w.label}
            </label>
          ))}
        </div>
        <p id="work-times-help" className="text-sm text-muted-foreground">
          Plans use this until Autonoetic has observed when you usually work.
        </p>
      </fieldset>

      <fieldset className="flex flex-col gap-2" aria-describedby="language-help">
        <legend className="mb-1 text-sm font-medium">Languages you write in</legend>
        <div className="flex flex-wrap gap-4">
          {LANGUAGES.map((lang) => (
            <label key={lang.id} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4 accent-primary"
                checked={draft.language_prefs.includes(lang.id)}
                onChange={(e) =>
                  set(
                    "language_prefs",
                    e.target.checked
                      ? [...draft.language_prefs, lang.id]
                      : draft.language_prefs.filter((l) => l !== lang.id),
                  )
                }
              />
              {lang.label}
            </label>
          ))}
        </div>
        <p id="language-help" className={draft.language_prefs.length === 0 ? "text-sm text-destructive" : "text-sm text-muted-foreground"}>
          {draft.language_prefs.length === 0
            ? "Choose at least one language."
            : "Answers come back in the language of your question."}
        </p>
      </fieldset>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={!dirty || save.isPending || draft.language_prefs.length === 0 || !draft.display_name.trim()}>
          {save.isPending ? "Saving…" : "Save profile"}
        </Button>
        <span role="status" className="text-sm">
          {save.isSuccess ? "Saved." : null}
          {save.isError ? <span className="text-destructive">{describeError(save.error)}</span> : null}
        </span>
      </div>
    </form>
  );
}

export function ProfileForm() {
  // Owned here so "Saved." survives the re-mount that follows a successful save.
  const save = useSaveProfile();
  const profile = useQuery({
    queryKey: queryKeys.profile,
    queryFn: () => unwrap(api().GET("/api/v1/profile")),
  });
  if (profile.isPending) return <Pending label="Loading your profile" />;
  if (profile.isError) return <PanelError error={profile.error} onRetry={() => void profile.refetch()} />;
  // Re-mount the fields when the saved profile changes, so the draft starts from it.
  return <ProfileFields key={profile.dataUpdatedAt} profile={profile.data} save={save} />;
}
