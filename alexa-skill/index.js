const Alexa = require("ask-sdk-core");

/**
 * Handles the initial skill launch.
 * The user must invoke the skill at least once so we can capture their userId
 * for the Skill Messaging API.
 */
const LaunchRequestHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) === "LaunchRequest"
    );
  },
  handle(handlerInput) {
    const userId = handlerInput.requestEnvelope.context.System.user.userId;
    console.log("=== USER ID (save this to .env as ALEXA_USER_ID) ===");
    console.log(userId);

    return handlerInput.responseBuilder
      .speak(
        "Meeting reminders skill is active. " +
          "I will announce your Outlook meetings five minutes before they start. " +
          "Please make sure you have granted reminders permission in the Alexa app."
      )
      .getResponse();
  },
};

/**
 * Handles messages sent by the server via the Skill Messaging API.
 * Creates a reminder on the user's Alexa device.
 */
const SkillMessageReceivedHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) ===
      "Messaging.MessageReceived"
    );
  },
  async handle(handlerInput) {
    const message = handlerInput.requestEnvelope.request.message;

    if (!message || message.type !== "CREATE_REMINDER") {
      console.log("Unknown message type:", message?.type);
      return handlerInput.responseBuilder.getResponse();
    }

    const { subject, startTime, location } = message.meeting;
    const meetingTime = new Date(startTime);

    // Reminder fires 5 minutes before the meeting
    const reminderTime = new Date(meetingTime.getTime() - 5 * 60 * 1000);

    // Don't create reminders for meetings that already started
    if (reminderTime <= new Date()) {
      console.log(`Skipping past reminder for: ${subject}`);
      return handlerInput.responseBuilder.getResponse();
    }

    const locationText = location ? ` in ${location}` : "";
    const spokenText = `Your meeting "${subject}"${locationText} starts in 5 minutes.`;

    const reminderRequest = {
      requestTime: new Date().toISOString(),
      trigger: {
        type: "SCHEDULED_ABSOLUTE",
        scheduledTime: reminderTime.toISOString(),
        timeZoneId: undefined, // Uses device default timezone
      },
      alertInfo: {
        spokenInfo: {
          content: [
            {
              locale: "en-US",
              text: spokenText,
              ssml: `<speak>${spokenText}</speak>`,
            },
          ],
        },
      },
      pushNotification: {
        status: "ENABLED",
      },
    };

    try {
      const reminderClient =
        handlerInput.serviceClientFactory.getReminderManagementServiceClient();
      const result = await reminderClient.createReminder(reminderRequest);
      console.log(`Reminder created for "${subject}" at ${reminderTime.toISOString()}:`, result);
    } catch (err) {
      console.error("Failed to create reminder:", err.message || err);
      if (err.statusCode === 401) {
        console.error(
          "User has not granted reminders permission. " +
            "They need to enable it in the Alexa app under Skill Permissions."
        );
      }
    }

    return handlerInput.responseBuilder.getResponse();
  },
};

/**
 * Handles the "check status" intent so users can verify the skill is working.
 */
const StatusIntentHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) === "IntentRequest" &&
      Alexa.getIntentName(handlerInput.requestEnvelope) === "StatusIntent"
    );
  },
  handle(handlerInput) {
    return handlerInput.responseBuilder
      .speak(
        "Meeting reminders skill is running. " +
          "Your Outlook calendar is being monitored for upcoming meetings."
      )
      .getResponse();
  },
};

const HelpIntentHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) === "IntentRequest" &&
      Alexa.getIntentName(handlerInput.requestEnvelope) === "AMAZON.HelpIntent"
    );
  },
  handle(handlerInput) {
    return handlerInput.responseBuilder
      .speak(
        "This skill creates reminders five minutes before your Outlook calendar meetings. " +
          "Make sure you have granted reminders permission in the Alexa app settings for this skill."
      )
      .getResponse();
  },
};

const CancelAndStopIntentHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) === "IntentRequest" &&
      (Alexa.getIntentName(handlerInput.requestEnvelope) ===
        "AMAZON.CancelIntent" ||
        Alexa.getIntentName(handlerInput.requestEnvelope) ===
          "AMAZON.StopIntent")
    );
  },
  handle(handlerInput) {
    return handlerInput.responseBuilder.speak("Goodbye.").getResponse();
  },
};

const SessionEndedRequestHandler = {
  canHandle(handlerInput) {
    return (
      Alexa.getRequestType(handlerInput.requestEnvelope) ===
      "SessionEndedRequest"
    );
  },
  handle(handlerInput) {
    console.log(
      "Session ended:",
      JSON.stringify(handlerInput.requestEnvelope.request)
    );
    return handlerInput.responseBuilder.getResponse();
  },
};

const ErrorHandler = {
  canHandle() {
    return true;
  },
  handle(handlerInput, error) {
    console.error("Error handled:", error.message);
    return handlerInput.responseBuilder
      .speak("Sorry, something went wrong with the meeting reminders skill.")
      .getResponse();
  },
};

exports.handler = Alexa.SkillBuilders.custom()
  .addRequestHandlers(
    LaunchRequestHandler,
    SkillMessageReceivedHandler,
    StatusIntentHandler,
    HelpIntentHandler,
    CancelAndStopIntentHandler,
    SessionEndedRequestHandler
  )
  .addErrorHandlers(ErrorHandler)
  .withApiClient(new Alexa.DefaultApiClient())
  .lambda();
