/** F5: the robustness findings of the second audit. */
export const robustness = {
  "notice.service.diskFull": "The disk is full, so this was not finished. Free some space on the disk, then try again. ({error})",
  "notice.service.operationFailed": "The computer could not carry out a file or system operation, so this was not finished: {error}",
} as const;
