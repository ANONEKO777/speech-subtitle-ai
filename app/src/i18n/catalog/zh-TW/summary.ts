import type { summary as en } from "../en/summary";

export const summary = {
  "summary.jump": "跳到 {time}",
  "summary.empty": "這個語言還沒有重點摘要。",
  "summary.aiNote": "摘要由 AI 產生，內容可能有誤，請以原片為準",
} satisfies Record<keyof typeof en, string>;
