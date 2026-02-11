# Outlook → Alexa Meeting Reminders

Automatically sets audible Alexa reminders on your Echo Show 5 minutes before
meetings on your Outlook calendar.

## How It Works

```
┌──────────────────────────────┐
│  Node.js Polling Service     │
│  (runs on your laptop/server)│
│                              │
│  1. Polls Outlook via        │
│     Microsoft Graph API      │
│  2. Sends reminder requests  │
│     via Alexa Skill Messaging│
└──────────┬───────────────────┘
           │
           ▼
┌──────────────────────────────┐
│  Alexa Skill (AWS Lambda)    │
│                              │
│  Receives message, creates   │
│  a scheduled Reminder via    │
│  the Alexa Reminders API     │
└──────────┬───────────────────┘
           │
           ▼
┌──────────────────────────────┐
│  Echo Show on your desk      │
│                              │
│  Plays alarm chime + shows   │
│  "Your meeting starts in     │
│   5 minutes" at the          │
│   scheduled time             │
└──────────────────────────────┘
```

## Prerequisites

- Node.js 18+
- An AWS account (for the Alexa skill Lambda)
- A Microsoft 365 / Outlook account
- An Amazon developer account
- An Alexa Echo Show device

## Setup

### Step 1: Azure AD App Registration (Microsoft Graph)

1. Go to [Azure Portal → App registrations](https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade)
2. Click **New registration**
   - Name: `Outlook Meeting Reminders`
   - Supported account types: **Single tenant**
   - Redirect URI: leave blank (not needed for daemon apps)
3. After creation, note the **Application (client) ID** and **Directory (tenant) ID**
4. Go to **Certificates & secrets** → **New client secret** → copy the secret value
5. Go to **API permissions** → **Add a permission** → **Microsoft Graph** → **Application permissions**
   - Add `Calendars.Read`
6. Click **Grant admin consent** (requires admin privileges in your tenant)

Save these values for your `.env`:
```
MS_TENANT_ID=<directory/tenant id>
MS_CLIENT_ID=<application/client id>
MS_CLIENT_SECRET=<client secret value>
MS_USER_ID=<your email or user object id>
```

### Step 2: Create the Alexa Skill

1. Go to the [Alexa Developer Console](https://developer.amazon.com/alexa/console/ask)
2. Click **Create Skill**
   - Skill name: `Outlook Meeting Reminders`
   - Default language: English (US)
   - Model: **Custom**
   - Hosting: **Provision your own** (we'll use AWS Lambda)
3. In the skill builder:
   - Go to **Interaction Model** → **JSON Editor** and paste the contents of
     `alexa-skill/models/en-US.json`
   - Click **Save Model** → **Build Model**
4. Go to **Permissions** (in the sidebar) and enable **Reminders**
5. Go to **Endpoint** and set the **Default Region** to your Lambda ARN
   (see Step 3 below)

### Step 3: Deploy the Lambda Function

1. Package the skill code:
   ```bash
   npm run deploy-skill
   ```
   This creates `alexa-skill.zip` in the project root.

2. In the [AWS Lambda Console](https://console.aws.amazon.com/lambda):
   - Click **Create function**
   - Name: `outlook-meeting-reminders`
   - Runtime: **Node.js 18.x**
   - Upload the `alexa-skill.zip` file
   - Set handler to `index.handler`
   - Add an **Alexa Skills Kit** trigger and paste your Skill ID

3. Copy the Lambda ARN back into the Alexa skill endpoint (Step 2.5 above)

### Step 4: Get Your Alexa User ID

1. Open the Alexa app on your phone
2. Enable your new skill and **grant reminders permission**
3. Say: **"Alexa, open meeting reminders"**
4. Check the Lambda CloudWatch logs — the `userId` will be printed
5. Copy it to your `.env` as `ALEXA_USER_ID`

### Step 5: Get Alexa Skill Messaging Credentials

1. In the Alexa Developer Console, go to your skill → **Permissions**
2. At the bottom, find **Alexa Skill Messaging** credentials
3. Copy the **Client Id** and **Client Secret**
4. Save them in your `.env`:
   ```
   ALEXA_SKILL_CLIENT_ID=<skill messaging client id>
   ALEXA_SKILL_CLIENT_SECRET=<skill messaging client secret>
   ALEXA_SKILL_ID=<your skill id, starts with amzn1.ask.skill.>
   ```

### Step 6: Configure and Run

1. Install dependencies:
   ```bash
   npm install
   ```

2. Copy the example env file and fill in all values:
   ```bash
   cp .env.example .env
   # Edit .env with your values from steps 1-5
   ```

3. Start the service:
   ```bash
   npm start
   ```

The service polls your Outlook calendar every 15 minutes (configurable) and
sends reminder requests to your Alexa skill for any meetings starting within
the look-ahead window. Your Echo Show will play an audible alarm and display
the meeting name 5 minutes before each meeting.

## Configuration

All settings are in `.env`:

| Variable | Description | Default |
|---|---|---|
| `POLL_INTERVAL_MINUTES` | How often to check the calendar | `15` |
| `REMINDER_MINUTES_BEFORE` | Minutes before meeting to fire reminder | `5` |

## Running as a Background Service

To keep this running permanently on your laptop, you can use `pm2`:

```bash
npm install -g pm2
pm2 start src/index.js --name meeting-reminders
pm2 save
pm2 startup  # follow instructions to auto-start on boot
```

Or on Linux with systemd, create `/etc/systemd/system/meeting-reminders.service`:

```ini
[Unit]
Description=Outlook Alexa Meeting Reminders
After=network.target

[Service]
Type=simple
WorkingDirectory=/path/to/this/project
ExecStart=/usr/bin/node src/index.js
Restart=always
EnvironmentFile=/path/to/this/project/.env

[Install]
WantedBy=multi-user.target
```

Then:
```bash
sudo systemctl enable meeting-reminders
sudo systemctl start meeting-reminders
```

## Troubleshooting

- **"Missing required environment variables"** — Make sure `.env` has all values
  from `.env.example` filled in.
- **401 on Graph API** — Check that admin consent was granted for `Calendars.Read`
  and that the client secret hasn't expired.
- **Reminder not firing on Echo Show** — Open the Alexa app, go to the skill,
  and verify that **Reminders** permission is enabled.
- **"User has not granted reminders permission"** in Lambda logs — The user needs
  to enable reminders permission for the skill in the Alexa app.

## Project Structure

```
├── .env.example              # Environment variable template
├── package.json              # Server-side dependencies
├── src/
│   ├── index.js              # Main polling orchestrator
│   ├── outlook-calendar.js   # Microsoft Graph calendar client
│   └── alexa-messaging.js    # Alexa Skill Messaging API client
└── alexa-skill/
    ├── package.json          # Lambda dependencies
    ├── index.js              # Alexa skill Lambda handler
    ├── skill.json            # Skill manifest
    └── models/
        └── en-US.json        # Interaction model
```
