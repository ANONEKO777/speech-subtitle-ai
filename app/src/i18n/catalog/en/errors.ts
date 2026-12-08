export const errors = {
  "errors.jobRunning": "This video is being processed. Please wait for it to finish, then try again.",
  "errors.backendLost": "The connection to the background service was lost, so this run stopped. The app starts the service again by itself, so there is no need to restart the app. Finished steps are kept: pick the video in the list below to go on.",
  "errors.updateUnreadable": "The update check returned a result the app could not understand.",
  "errors.updateIncomplete": "The update did not finish.",
  "errors.fileUnopenable": "Could not open this file: {file}. Check that it is still there and that you are allowed to read it.",
  "errors.mediaUnreadable": "{file} could not be read as a video or audio file. It may be damaged or incomplete, or not a video at all.",
  "errors.audioUnextracted": "The sound could not be taken out of {file}. The file may be damaged, or the computer may be short of memory or disk space.",
  "errors.componentsMissing": "Some components this needs are not installed. They may be missing or still downloading. Open Settings to check and download them.",
  "errors.details": "Technical details",
  "errors.openSettings": "Open Settings",
  "errors.windowFailed": "Something went wrong on this screen. Your finished work is saved. Reload the window to go on.",
  "errors.reload": "Reload",
} as const;
