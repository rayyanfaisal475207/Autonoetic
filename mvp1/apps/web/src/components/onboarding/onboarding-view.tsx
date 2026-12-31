"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { PanelError, Pending } from "@/components/panel-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/ui/page-header";
import { api, describeError, queryKeys, unwrap } from "@/lib/api";
import { formatDue } from "@/lib/due";
import { goalKeys, type Onboarding, type OnboardingAnswers } from "@/lib/goals";

type Question = Onboarding["questions"][number];
type Answers = { [K in keyof OnboardingAnswers]: OnboardingAnswers[K] };

const MODE_TEXT: Record<string, string> = { off: "Off", minimal: "Minimal", balanced: "Balanced", high: "High" };

/** The questions still to ask: one that follows a skipped or empty question is skipped with it.
 * A question not reached yet (undefined) keeps its follow-ups, so the count doesn't jump. */
function visible(questions: readonly Question[], answers: Answers): Question[] {
  return questions.filter((q) => !q.follows || answers[q.follows as keyof Answers] !== null);
}

function QuestionField({ question, answers, set }: { question: Question; answers: Answers; set: (a: Answers) => void }) {
  const id = useId();
  const key = question.id as keyof Answers;
  const value = answers[key];
  switch (question.type) {
    case "date":
      return (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={id}>{question.text}</Label>
          <Input id={id} type="date" className="w-44" value={(value as string | null) ?? ""}
            onChange={(e) => set({ ...answers, [key]: e.target.value || null })} />
        </div>
      );
    case "choice":
      return (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-sm font-medium">{question.text}</legend>
          {question.options.map((o) => (
            <label key={o.value} className="flex items-center gap-2 text-sm">
              <input type="radio" name={id} value={o.value} checked={value === o.value} onChange={() => set({ ...answers, [key]: o.value })} />
              {o.label}
            </label>
          ))}
        </fieldset>
      );
    case "multi_choice": {
      const chosen = (value as string[] | null) ?? [];
      return (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-sm font-medium">{question.text}</legend>
          {question.options.map((o) => (
            <label key={o.value} className="flex items-center gap-2 text-sm">
              <input type="checkbox" value={o.value} checked={chosen.includes(o.value)}
                onChange={(e) => {
                  const next = e.target.checked ? [...chosen, o.value] : chosen.filter((v) => v !== o.value);
                  set({ ...answers, [key]: next.length ? next : null });
                }} />
              {o.label}
            </label>
          ))}
        </fieldset>
      );
    }
    case "time_range": {
      const range = (value as { start: string; end: string } | null) ?? { start: "", end: "" };
      const change = (part: "start" | "end", v: string) => {
        const next = { ...range, [part]: v };
        set({ ...answers, [key]: next.start && next.end ? next : next.start || next.end ? next : null });
      };
      return (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1 text-sm font-medium">{question.text}</legend>
          <div className="flex flex-wrap gap-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor={`${id}-start`}>From</Label>
              <Input id={`${id}-start`} type="time" className="w-32" value={range.start} onChange={(e) => change("start", e.target.value)} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor={`${id}-end`}>Until</Label>
              <Input id={`${id}-end`} type="time" className="w-32" value={range.end} onChange={(e) => change("end", e.target.value)} />
            </div>
          </div>
        </fieldset>
      );
    }
    default:
      return (
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={id}>{question.text}</Label>
          <Input id={id} maxLength={200} value={(value as string | null) ?? ""}
            onChange={(e) => set({ ...answers, [key]: e.target.value.trim() ? e.target.value : null })} />
        </div>
      );
  }
}

function answerText(q: Question, a: Answers): string | null {
  const v = a[q.id as keyof Answers];
  if (v == null) return null;
  if (q.type === "date") return formatDue(v as string);
  if (q.type === "time_range") {
    const r = v as { start: string; end: string };
    return `${r.start}–${r.end}`;
  }
  if (q.type === "choice") return q.options.find((o) => o.value === v)?.label ?? String(v);
  if (q.type === "multi_choice") return (v as string[]).map((x) => q.options.find((o) => o.value === x)?.label ?? x).join(", ");
  return String(v);
}

/** A complete time range or none: half a range is not sent. */
function cleaned(a: Answers): Answers {
  const out = { ...a };
  if (out.quiet_hours && (!out.quiet_hours.start || !out.quiet_hours.end)) out.quiet_hours = null;
  for (const k of ["goal", "goal_done_when", "second_goal"] as const) if (typeof out[k] === "string") out[k] = out[k]!.trim() || null;
  return out;
}

/**
 * The onboarding interview (wireframe §24; REQ-4.13-04): typed questions, one at a time, every
 * one skippable, and so is the whole interview. Answers seed draft goals and preferences; goals
 * stay drafts until the user confirms each one (REQ-4.13-02).
 */
export function OnboardingView() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: goalKeys.onboarding, queryFn: () => unwrap(api().GET("/api/v1/onboarding")) });
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<Answers>({});
  const [again, setAgain] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);
  const save = useMutation({
    mutationFn: (body: { answers?: Answers; skip?: boolean }) => unwrap(api().POST("/api/v1/onboarding", { body })),
    onSuccess: (out) => {
      queryClient.setQueryData(goalKeys.onboarding, out);
      void queryClient.invalidateQueries({ queryKey: goalKeys.all });
      void queryClient.invalidateQueries({ queryKey: queryKeys.profile });
      setAgain(false);
    },
  });
  // Each new question takes focus, so a screen reader reads it and Tab starts from it.
  // Not on first load: the page's own focus order starts there.
  useEffect(() => {
    if (moved.current) heading.current?.focus();
    moved.current = true;
  }, [step]);

  if (state.isPending) return <Pending label="Loading the questions" />;
  if (state.isError) return <PanelError error={state.error} onRetry={() => void state.refetch()} title="The questions couldn't load" />;

  const header = <PageHeader title="A few questions about your goals" description="Every question can be skipped, and so can the whole interview." />;
  const data = state.data;
  if (data.status !== "not_started" && !again) {
    return (
      <div className="mx-auto flex w-full max-w-[640px] flex-col gap-6">
        {header}
        <Card className="flex flex-col gap-3 p-6">
          <p role="status" className="text-sm">
            {data.status === "skipped"
              ? "No problem. You can do this later from Goals."
              : `Saved. ${data.goal_ids?.length ? `${data.goal_ids.length} draft goal${data.goal_ids.length === 1 ? "" : "s"} wait for you to confirm.` : "Your preferences are saved."}`}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="primary">
              <Link href="/goals">Review goals</Link>
            </Button>
            <Button variant="outline" onClick={() => { setAgain(true); setStep(0); setAnswers({}); }}>
              Answer again
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const questions = visible(data.questions, answers);
  const reviewing = step >= questions.length;
  const question = questions[step];
  const next = (event: FormEvent) => {
    event.preventDefault();
    // Next with nothing entered counts as a skip, so its follow-up questions go too.
    if (question && answers[question.id as keyof Answers] === undefined) setAnswers({ ...answers, [question.id]: null });
    setStep((s) => s + 1);
  };
  const skip = () => {
    if (question) setAnswers({ ...answers, [question.id]: null });
    setStep((s) => s + 1);
  };

  return (
    <div className="mx-auto flex w-full max-w-[640px] flex-col gap-6">
      {header}
      {reviewing ? (
        <Card className="flex flex-col gap-4 p-6">
          <h2 ref={heading} tabIndex={-1} className="text-h3 font-semibold outline-none">
            Here is what you told us
          </h2>
          <dl className="flex flex-col gap-2 text-sm">
            {data.questions.map((q) => {
              const text = answerText(q, answers);
              return (
                <div key={q.id} className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
                  <dt className="text-muted-foreground sm:w-64 sm:shrink-0">{q.text}</dt>
                  <dd className="flex flex-wrap items-center gap-2">
                    {text ?? <span className="text-muted-foreground italic">Skipped</span>}
                    {text && (q.id === "goal" || q.id === "second_goal") ? <Badge tone="warning">Draft</Badge> : null}
                    {q.id === "notification_mode" && text ? <span className="text-muted-foreground">({MODE_TEXT[answers.notification_mode!]})</span> : null}
                  </dd>
                </div>
              );
            })}
          </dl>
          <p className="text-sm text-muted-foreground">Goals stay drafts until you confirm each one.</p>
          {save.isError ? <p role="alert" className="text-sm text-destructive">{describeError(save.error)}</p> : null}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => setStep(0)}>
              Edit answers
            </Button>
            <Button variant="primary" className="ml-auto" loading={save.isPending} disabled={save.isPending}
              onClick={() => save.mutate({ answers: cleaned(answers) })}>
              Save
            </Button>
          </div>
        </Card>
      ) : question ? (
        <Card className="p-6">
          <form onSubmit={next} className="flex flex-col gap-4">
            <h2 ref={heading} tabIndex={-1} className="text-caption font-semibold tracking-[0.08em] text-muted-foreground uppercase outline-none">
              Question {step + 1} of {questions.length}
            </h2>
            <QuestionField question={question} answers={answers} set={setAnswers} />
            {save.isError ? <p role="alert" className="text-sm text-destructive">{describeError(save.error)}</p> : null}
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="ghost" disabled={save.isPending} onClick={() => save.mutate({ skip: true })}>
                Skip all
              </Button>
              {step > 0 ? (
                <Button type="button" variant="ghost" onClick={() => setStep((s) => s - 1)}>
                  Back
                </Button>
              ) : null}
              <Button type="button" variant="outline" className="ml-auto" onClick={skip}>
                Skip
              </Button>
              <Button type="submit" variant="primary">
                Next
              </Button>
            </div>
          </form>
        </Card>
      ) : null}
    </div>
  );
}
