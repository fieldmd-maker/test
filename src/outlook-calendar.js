const msal = require("@azure/msal-node");
const graph = require("@microsoft/microsoft-graph-client");

class OutlookCalendar {
  constructor({ tenantId, clientId, clientSecret, userId }) {
    this.userId = userId;
    this.cca = new msal.ConfidentialClientApplication({
      auth: {
        clientId,
        authority: `https://login.microsoftonline.com/${tenantId}`,
        clientSecret,
      },
    });
    this._graphClient = null;
  }

  async _getGraphClient() {
    if (this._graphClient) return this._graphClient;

    const tokenResponse = await this.cca.acquireTokenByClientCredential({
      scopes: ["https://graph.microsoft.com/.default"],
    });

    this._graphClient = graph.Client.init({
      authProvider: (done) => done(null, tokenResponse.accessToken),
    });

    // Token expires after ~1 hour; clear cached client so it re-authenticates
    setTimeout(() => {
      this._graphClient = null;
    }, 50 * 60 * 1000);

    return this._graphClient;
  }

  /**
   * Fetch calendar events within a time window.
   * Returns an array of { id, subject, startTime, endTime, location, organizer }.
   */
  async getUpcomingEvents(fromDate, toDate) {
    const client = await this._getGraphClient();

    const response = await client
      .api(`/users/${this.userId}/calendarView`)
      .query({
        startDateTime: fromDate.toISOString(),
        endDateTime: toDate.toISOString(),
        $select: "id,subject,start,end,location,organizer,isCancelled",
        $orderby: "start/dateTime",
        $top: 50,
      })
      .get();

    return (response.value || [])
      .filter((event) => !event.isCancelled)
      .map((event) => ({
        id: event.id,
        subject: event.subject || "(No subject)",
        startTime: new Date(event.start.dateTime + "Z"),
        endTime: new Date(event.end.dateTime + "Z"),
        location: event.location?.displayName || "",
        organizer: event.organizer?.emailAddress?.name || "",
      }));
  }
}

module.exports = OutlookCalendar;
