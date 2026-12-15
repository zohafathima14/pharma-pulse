const CALENDAR_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

const calendarFormatter = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  timeZone: 'UTC',
});

const dateTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
});

/**
 * Format an exact YYYY-MM-DD calendar date without local-timezone off-by-one shift.
 */
export function formatCalendarDate(value: string | null | undefined): string {
  if (!value) return '—';
  const match = CALENDAR_DATE_RE.exec(value.trim());
  if (!match) return value;
  const year = Number(match[1]);
  const month = Number(match[2]) - 1;
  const day = Number(match[3]);
  const utcDate = new Date(Date.UTC(year, month, day));
  if (Number.isNaN(utcDate.getTime())) return value;
  return calendarFormatter.format(utcDate);
}

/**
 * Format an ISO timestamp in local readable display.
 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return dateTimeFormatter.format(parsed);
}

/**
 * Return today's calendar date in YYYY-MM-DD (UTC ISO date prefix).
 */
export function getTodayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

/**
 * Validate an exact YYYY-MM-DD calendar date (rejects invalid days like 2026-02-30).
 */
export function isValidExactDate(value: string): boolean {
  const match = CALENDAR_DATE_RE.exec(value.trim());
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}
