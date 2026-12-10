import type { Translate } from "../i18n";
import type { ProfileId } from "./types";

export const profileName = (id: ProfileId, t: Translate): string => t(`profile.name.${id}`);

/** The GPU profiles of a Linux PC run on Vulkan, for NVIDIA and AMD cards, so two blurbs name both. */
export function profileBlurb(id: ProfileId, t: Translate, linux = false): string {
  if (linux && id === "gpu-24gb") return t("profile.blurb.gpu-24gb.linux");
  if (linux && id === "cpu") return t("profile.blurb.cpu.linux");
  return t(`profile.blurb.${id}`);
}
