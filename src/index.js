require("dotenv").config();

const OutlookCalendar = require("./outlook-calendar");
const AlexaMessaging = require("./alexa-messaging");

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------

const config = {
  ms: {
    tenantId: process.env.MS_TENANT_ID,
    clientId: process.env.MS_CLIENT_ID,
    clientSecret: process.env.MS_CLIENT_SECRET,
    userId: process.env.MS_USER_ID,
  },
  alexa: {
    skillClientId: process.env.ALEXA_SKILL_CLIENT_ID,
    skillClientSecret: process.env.ALEXA_SKILL_CLIENT_SECRET,
    skillId: process.env.ALEXA_SKILL_ID,
    alexaUserId: process.env.ALEXA_USER_ID,
  },
  pollIntervalMinutes: parseInt(process.env.POLL_INTERVAL_MINUTES || "15", 10),
  reminderMinutesBefore: parseInt(
    process.env.REMINDER_MINUTES_BEFORE || "5",
    10
  ),
};

function validateConfig() {
  const missing = [];
  for (const [key, value] of Object.entries(config.ms)) {
    if (!value) missing.push(`MS_${key.replace(/([A-Z])/g, "_$1").toUpperCase()}`);
  }
  for (const [key, value] of Object.entries(config.alexa)) {
    if (!value) missing.push(key.toUpperCase());
  }
  if (missing.length > 0) {
    console.error("Missing required environment variables:");
    missing.forEach((v) => console.error(`  - ${v}`));
    console.error("\nCopy .env.example to .env and fill in all values.");
    process.exit(1);
  }
}

// ---------------------------------------------------------------------------
// State: track which meetings already have reminders scheduled
// ---------------------------------------------------------------------------

// Set of Outlook event IDs for which we've already sent a reminder request
const scheduledReminders = new Set();

// Clean out old event IDs periodically (events older than 24 hours)
const eventTimestamps = new Map(); // eventId -> meeting startTime

function cleanOldEntries() {
  const cutoff = Date.now() - 24 * 60 * 60 * 1000;
  for (const [id, startTime] of eventTimestamps) {
    if (startTime < cutoff) {
      scheduledReminders.delete(id);
      eventTimestamps.delete(id);
    }
  }
}

// ---------------------------------------------------------------------------
// Main loop
// ---------------------------------------------------------------------------

async function pollAndSchedule(calendar, alexa) {
  const now = new Date();
  // Look ahead: poll interval + reminder buffer + 10 min padding
  const lookAheadMs =
    (config.pollIntervalMinutes + config.reminderMinutesBefore + 10) * 60 * 1000;
  const windowEnd = new Date(now.getTime() + lookAheadMs);

  console.log(
    `[${now.toISOString()}] Polling calendar: ${now.toISOString()} → ${windowEnd.toISOString()}`
  );

  let events;
  try {
    events = await calendar.getUpcomingEvents(now, windowEnd);
  } catch (err) {
    console.error("Failed to fetch calendar events:", err.message);
    return;
  }

  console.log(`  Found ${events.length} upcoming event(s)`);

  for (const event of events) {
    if (scheduledReminders.has(event.id)) {
      continue; // Already scheduled
    }

    const reminderTime = new Date(
      event.startTime.getTime() - config.reminderMinutesBefore * 60 * 1000
    );

    // Only schedule if the reminder time is still in the future
    if (reminderTime <= now) {
      console.log(`  Skipping (already past reminder time): ${event.subject}`);
      continue;
    }

    console.log(
      `  Scheduling reminder for: "${event.subject}" at ${event.startTime.toISOString()}`
    );

    try {
      await alexa.sendReminderRequest({
        subject: event.subject,
        startTime: event.startTime.toISOString(),
        location: event.location,
      });

      scheduledReminders.add(event.id);
      eventTimestamps.set(event.id, event.startTime.getTime());
      console.log(`  ✓ Reminder request sent for: "${event.subject}"`);
    } catch (err) {
      console.error(
        `  ✗ Failed to send reminder for "${event.subject}":`,
        err.response?.data || err.message
      );
    }
  }

  cleanOldEntries();
}

async function main() {
  validateConfig();

  const calendar = new OutlookCalendar(config.ms);
  const alexa = new AlexaMessaging(config.alexa);

  console.log("Outlook → Alexa Meeting Reminders");
  console.log("==================================");
  console.log(`Poll interval:     ${config.pollIntervalMinutes} minutes`);
  console.log(`Reminder lead:     ${config.reminderMinutesBefore} minutes before meeting`);
  console.log(`Outlook user:      ${config.ms.userId}`);
  console.log("");

  // Initial poll
  await pollAndSchedule(calendar, alexa);

  // Schedule recurring polls
  const intervalMs = config.pollIntervalMinutes * 60 * 1000;
  setInterval(() => pollAndSchedule(calendar, alexa), intervalMs);

  console.log(
    `\nPolling every ${config.pollIntervalMinutes} minutes. Press Ctrl+C to stop.\n`
  );
}

main().catch((err) => {
  console.error("Fatal error:", err);
  process.exit(1);
});
