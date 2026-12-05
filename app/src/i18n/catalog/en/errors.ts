export const errors = {
  "errors.jobRunning": "This video is being processed. Please wait for it to finish, then try again.",
  "errors.backendLost": "The connection to the background service was lost, so this run stopped. The app starts the service again by itself, so there is no need to restart the app. Finished steps are kept: pick the video in the list below to go on.",
  "errors.updateUnreadable": "The update check returned a result the app could not understand.",
  "errors.updateIncomplete": "The update did not finish.",
} as const;
