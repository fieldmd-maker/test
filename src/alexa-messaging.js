const axios = require("axios");

class AlexaMessaging {
  constructor({ skillClientId, skillClientSecret, skillId, alexaUserId }) {
    this.skillClientId = skillClientId;
    this.skillClientSecret = skillClientSecret;
    this.skillId = skillId;
    this.alexaUserId = alexaUserId;
    this._accessToken = null;
    this._tokenExpiry = 0;
  }

  /**
   * Get an LWA access token for the Skill Messaging API.
   */
  async _getAccessToken() {
    if (this._accessToken && Date.now() < this._tokenExpiry) {
      return this._accessToken;
    }

    const response = await axios.post(
      "https://api.amazon.com/auth/o2/token",
      new URLSearchParams({
        grant_type: "client_credentials",
        client_id: this.skillClientId,
        client_secret: this.skillClientSecret,
        scope: "alexa:skill_messaging",
      }).toString(),
      { headers: { "Content-Type": "application/x-www-form-urlencoded" } }
    );

    this._accessToken = response.data.access_token;
    // Expire 5 minutes early to avoid edge cases
    this._tokenExpiry = Date.now() + (response.data.expires_in - 300) * 1000;
    return this._accessToken;
  }

  /**
   * Send a message to the Alexa skill via the Skill Messaging API.
   * The skill's Lambda will receive a Messaging.MessageReceived request
   * and use it to create a reminder.
   *
   * @param {object} meetingInfo - { subject, startTime (ISO string), location }
   */
  async sendReminderRequest(meetingInfo) {
    const token = await this._getAccessToken();

    const url = `https://api.amazonalexa.com/v1/skillmessages/users/${this.alexaUserId}`;

    await axios.post(
      url,
      {
        data: {
          type: "CREATE_REMINDER",
          meeting: {
            subject: meetingInfo.subject,
            startTime: meetingInfo.startTime,
            location: meetingInfo.location,
          },
        },
        expiresAfterSeconds: 300,
      },
      {
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
      }
    );
  }
}

module.exports = AlexaMessaging;
