import { useEffect, useState } from "react";
import { Loader2, Mail } from "lucide-react";
import { Switch } from "@/components/ui/switch";
import { ApiError, messageOf } from "@/lib/api/client";
import {
  getDailyReportSettings,
  updateDailyReportSettings,
  type DailyReportSettings,
} from "@/lib/api/analytics";
import { GrowthCard, GrowthChip } from "./studio-growth-ui";

const TIMEZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
  "Australia/Sydney",
  "UTC",
] as const;

function hourLabel(hour: number): string {
  if (hour === 0) return "12:00 AM";
  if (hour < 12) return `${hour}:00 AM`;
  if (hour === 12) return "12:00 PM";
  return `${hour - 12}:00 PM`;
}

/**
 * Daily results email toggle (owner/admin only, off by default).
 * The switch always shows the server's saved state: it changes only
 * after the update succeeds, never optimistically.
 */
export function DailyReportCard() {
  const [settings, setSettings] = useState<DailyReportSettings | null>(null);
  const [loadError, setLoadError] = useState("");
  const [restricted, setRestricted] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [saveError, setSaveError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getDailyReportSettings()
      .then((s) => {
        if (cancelled) return;
        setSettings(s);
        setLoadError("");
        setRestricted(false);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 403) {
          setRestricted(true);
          setLoadError("");
        } else {
          setLoadError(messageOf(err, "Couldn't load the daily report setting."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  async function save(enabled: boolean, timezone: string) {
    if (!settings || saving) return;
    setSaving(true);
    setMessage("");
    setSaveError("");
    try {
      const updated = await updateDailyReportSettings(enabled, timezone);
      setSettings(updated);
      setMessage(
        updated.enabled
          ? `Daily report email is on. It arrives at ${hourLabel(updated.send_hour_local)} (${updated.timezone}).`
          : "Daily report email is off.",
      );
    } catch (err) {
      setSaveError(
        messageOf(err, "Couldn't save this setting. Your previous setting is unchanged."),
      );
    } finally {
      setSaving(false);
    }
  }

  const zones =
    settings && !(TIMEZONES as readonly string[]).includes(settings.timezone)
      ? [settings.timezone, ...TIMEZONES]
      : [...TIMEZONES];

  return (
    <GrowthCard>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#E3F0EC] text-[#0F5C54]">
            <Mail className="size-5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h2 className="text-base font-bold">Daily report email</h2>
            <p className="mt-1 max-w-xl text-sm leading-relaxed text-[#5C665F]">
              Yesterday&apos;s enquiries, leads and bookings as counts only — no visitor names or
              message text — emailed to owners and admins each morning.
            </p>
          </div>
        </div>
        {settings && (
          <GrowthChip kind={settings.enabled ? "live" : "neutral"}>
            {settings.enabled ? "On" : "Off"}
          </GrowthChip>
        )}
      </div>

      {restricted ? (
        <p className="mt-3 text-sm text-[#5C665F]" role="status">
          Only owners and admins can see or change this setting.
        </p>
      ) : loadError ? (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p className="text-sm font-medium text-destructive" role="alert">
            {loadError}
          </p>
          <button
            type="button"
            onClick={() => setReloadKey((k) => k + 1)}
            className="inline-flex min-h-11 items-center rounded-[10px] border border-[#E7E0D4] bg-white px-4 text-sm font-semibold text-[#1C2420] hover:bg-[#FAF7F2] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0F5C54]"
          >
            Try again
          </button>
        </div>
      ) : !settings ? (
        <p className="mt-3 flex items-center gap-2 text-sm text-[#5C665F]" role="status">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          Loading daily report setting…
        </p>
      ) : (
        <div className="mt-4 grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label htmlFor="daily-report-enabled" className="text-sm font-medium">
              Email the daily report
              <span className="block text-[13px] font-normal text-[#5C665F]">
                Sent at {hourLabel(settings.send_hour_local)} in the timezone below.
              </span>
            </label>
            <span className="flex items-center gap-2">
              {saving && <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
              <Switch
                id="daily-report-enabled"
                className="h-6! min-h-6! w-11! rounded-full!"
                checked={settings.enabled}
                disabled={saving}
                onCheckedChange={(checked) => save(checked, settings.timezone)}
                aria-label="Email the daily report"
              />
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label htmlFor="daily-report-timezone">Timezone</label>
            <select
              id="daily-report-timezone"
              className="min-h-11 rounded-[10px] border border-[#E7E0D4] bg-white px-3 py-2"
              value={settings.timezone}
              disabled={saving}
              onChange={(e) => save(settings.enabled, e.target.value)}
            >
              {zones.map((zone) => (
                <option key={zone} value={zone}>
                  {zone.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </div>
          {!settings.delivery_configured && (
            <p className="rounded-xl border border-[#F0DDBE] bg-[#FBEEDD] px-3 py-2.5 text-sm text-[#6B4A10]">
              Email delivery is not configured yet, so no report will be sent until it is. Your
              on/off choice is still saved.
            </p>
          )}
          {message && (
            <p className="text-sm text-[#0B4741]" role="status">
              {message}
            </p>
          )}
          {saveError && (
            <p className="text-sm font-medium text-destructive" role="alert">
              {saveError}
            </p>
          )}
        </div>
      )}
    </GrowthCard>
  );
}
