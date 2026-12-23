import { useCallback, useEffect, useState } from "react";
import {
  getSubscription,
  getUsage,
  listPlans,
  type Plan,
  type Subscription,
  type UsageSnapshot,
} from "@/lib/api/billing";
import { messageOf } from "@/lib/api/client";
import { ProductGuide } from "./product-guide";
import { Loading, Notice } from "./studio-ui";
import { when } from "@/lib/studio-helpers";
import { StudioFrame } from "./studio";
import { GrowthCard, GrowthChip, GrowthPage } from "./studio-growth-ui";

// Live billing screen under /studio. Plans, subscription and usage are read
// from the API, each with its own error. Changing a plan is not connected yet.

// AI-cost metrics arrive in micro-USD; business users see dollars.
const metricValue = (metric: string, value: number) =>
  metric.includes("micro_usd")
    ? `$${(value / 1_000_000).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`
    : value.toLocaleString();

type Section<T> = { data: T | null; error: string };

function useSection<T>(load: () => Promise<T>, failure: string): Section<T> {
  const [state, setState] = useState<Section<T>>({ data: null, error: "" });
  useEffect(() => {
    let cancelled = false;
    load()
      .then((data) => {
        if (!cancelled) setState({ data, error: "" });
      })
      .catch((err) => {
        if (!cancelled) setState({ data: null, error: messageOf(err, failure) });
      });
    return () => {
      cancelled = true;
    };
  }, [load, failure]);
  return state;
}

export function BillingPage() {
  const subscription = useSection<Subscription>(
    getSubscription,
    "Couldn't load your subscription.",
  );
  // Loaders are memoised so useSection's effect runs once per mount
  // instead of refetching on every render.
  const loadUsage = useCallback(async () => {
    const snapshot = await getUsage();
    return { ...snapshot, metrics: Array.isArray(snapshot.metrics) ? snapshot.metrics : [] };
  }, []);
  const usage = useSection<UsageSnapshot>(loadUsage, "Couldn't load your usage.");
  const loadPlans = useCallback(async () => {
    const list = await listPlans();
    return Array.isArray(list.items) ? list.items : [];
  }, []);
  const plans = useSection<Plan[]>(loadPlans, "Couldn't load plans.");

  const current = subscription.data;

  return (
    <StudioFrame>
      <GrowthPage>
        <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Billing</h1>
        <p className="mt-2 text-muted-foreground">
          Billing opens at launch — no card needed today. Your plan and usage this period are below.
        </p>
        <div className="mt-4">
          <Notice>
            Billing is free right now and payments are off. Nothing on this screen charges you, and
            plan changes are not available yet.
          </Notice>
        </div>
        <ProductGuide
          whatItDoes="Shows your current plan, subscription status, and usage for this billing period. Nothing on this screen changes your plan or charges you."
          needs={[
            "Nothing to set up here. This screen reads your current subscription and usage.",
            "Plan changes and invoices are not available in the studio yet.",
          ]}
        />

        <section className="mt-5" aria-labelledby="subscription-heading">
          <h2 id="subscription-heading" className="text-xl font-semibold">
            Subscription
          </h2>
          <div className="mt-3">
            {subscription.error ? (
              <Notice kind="error">{subscription.error}</Notice>
            ) : current ? (
              <dl className="grid gap-3 rounded-lg border border-border bg-card p-4 text-sm sm:grid-cols-2 shadow-sm">
                <div>
                  <dt className="text-muted-foreground">Plan</dt>
                  <dd className="font-medium">{current.plan?.name ?? "Not available"}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Status</dt>
                  <dd className="font-medium">{current.status}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Billing cycle</dt>
                  <dd className="font-medium">{current.billing_cycle}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">Current period ends</dt>
                  <dd className="font-medium">{when(current.current_period_end)}</dd>
                </div>
                {current.cancel_at_period_end && (
                  <div className="sm:col-span-2 text-destructive">
                    This subscription is set to end at the close of the current period.
                  </div>
                )}
              </dl>
            ) : (
              <Loading label="Loading subscription…" />
            )}
          </div>
        </section>

        <section className="mt-6" aria-labelledby="usage-heading">
          <h2 id="usage-heading" className="text-xl font-semibold">
            Usage
          </h2>
          <div className="mt-3">
            {usage.error ? (
              <Notice kind="error">{usage.error}</Notice>
            ) : usage.data ? (
              usage.data.metrics.length === 0 ? (
                <p className="text-muted-foreground">No usage has been recorded yet.</p>
              ) : (
                <ul className="grid gap-3" aria-label="Usage metrics">
                  {usage.data.metrics.map((m) => (
                    <li
                      key={m.metric}
                      className="rounded-lg border border-border bg-card p-4 shadow-sm"
                    >
                      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
                        <span className="font-medium">{m.label}</span>
                        <span className="text-muted-foreground">
                          {metricValue(m.metric, m.used)}{" "}
                          {m.unlimited ? "· unlimited" : `of ${metricValue(m.metric, m.limit)}`}
                          {m.period ? ` · ${m.period}` : ""}
                        </span>
                      </div>
                      {!m.unlimited && (
                        <div
                          className="mt-2 h-2 overflow-hidden rounded bg-muted"
                          role="progressbar"
                          aria-label={m.label}
                          aria-valuemin={0}
                          aria-valuemax={100}
                          aria-valuenow={Math.min(100, m.percent)}
                        >
                          <div
                            className="h-full bg-primary"
                            style={{ width: `${Math.min(100, Math.max(0, m.percent))}%` }}
                          />
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <Loading label="Loading usage…" />
            )}
          </div>
        </section>

        <section className="mt-6" aria-labelledby="plans-heading">
          <h2 id="plans-heading" className="text-xl font-semibold">
            Plans
          </h2>
          <div className="mt-3">
            {plans.error ? (
              <Notice kind="error">{plans.error}</Notice>
            ) : plans.data ? (
              plans.data.length === 0 ? (
                <p className="text-muted-foreground">No plans are published yet.</p>
              ) : (
                <ul className="grid gap-3 sm:grid-cols-2" aria-label="Plans">
                  {plans.data.map((plan) => (
                    <li
                      key={plan.id}
                      className="rounded-lg border border-border bg-card p-4 shadow-sm"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-semibold">{plan.name}</h3>
                        {current?.plan_id === plan.id && (
                          <span className="rounded-full border border-border px-2 py-0.5 text-sm">
                            Current
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xl font-semibold">
                        {plan.price_cents === 0 ? "Free" : "Price announced at launch"}
                      </p>
                      {plan.description && (
                        <p className="mt-1 text-sm text-muted-foreground">{plan.description}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )
            ) : (
              <Loading label="Loading plans…" />
            )}
          </div>
          <p className="mt-4 text-sm text-muted-foreground">
            Plan changes are not available in the studio yet.
          </p>
        </section>
        <div className="grid gap-3 md:grid-cols-2">
          <GrowthCard>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-bold">Invoices</h2>
              <GrowthChip kind="soon">Opening soon</GrowthChip>
            </div>
            <p className="mt-1 text-sm text-[#5C665F]">
              No invoices yet. Invoices will appear here once billing opens at launch.
            </p>
          </GrowthCard>
          <GrowthCard>
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-bold">Payment methods</h2>
              <GrowthChip kind="soon">Opening soon</GrowthChip>
            </div>
            <p className="mt-1 text-sm text-[#5C665F]">
              No card is needed today, and no payment method is stored here.
            </p>
          </GrowthCard>
        </div>
      </GrowthPage>
    </StudioFrame>
  );
}
