import { useT } from "../i18n/I18nProvider";
import type { Playlist } from "./api";
import { sameName } from "./model";
import "./playlists.css";

/** The playlist the videos of a batch join once they have subtitles: none, one that exists, or one to make. */
export type After = { readonly kind: "none" } | { readonly kind: "list"; readonly id: string } | { readonly kind: "new"; readonly name: string };

export const NO_LIST: After = { kind: "none" };

/** No list id looks like it: ids are hex. */
const NEW = "+new";

/** A new list needs a name no other list has. */
export const afterReady = (after: After, lists: readonly Playlist[]) =>
  after.kind !== "new" || (after.name.trim() !== "" && !lists.some((l) => sameName(l.name, after.name)));

export function AfterChoice({ lists, value, onChange }: { lists: readonly Playlist[]; value: After; onChange: (after: After) => void }) {
  const { t } = useT();
  const taken = value.kind === "new" && lists.some((l) => sameName(l.name, value.name));
  return (
    <div className="add-after">
      <label className="add-lang">
        <span>{t("playlist.after")}</span>
        <select
          className="lang-select"
          data-testid="add-playlist"
          value={value.kind === "list" ? value.id : value.kind === "new" ? NEW : ""}
          onChange={(e) => {
            const v = e.target.value;
            onChange(v === "" ? NO_LIST : v === NEW ? { kind: "new", name: "" } : { kind: "list", id: v });
          }}
        >
          <option value="">{t("playlist.afterNone")}</option>
          {lists.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
          <option value={NEW}>{t("playlist.afterNew")}</option>
        </select>
      </label>
      {value.kind === "new" && (
        <input
          data-testid="add-playlist-name"
          aria-label={t("playlist.name")}
          placeholder={t("playlist.name")}
          aria-invalid={taken || undefined}
          maxLength={100}
          autoFocus
          value={value.name}
          onChange={(e) => onChange({ kind: "new", name: e.target.value })}
        />
      )}
      {taken && (
        <span className="pl-name-error" role="alert">
          {t("playlist.nameTaken")}
        </span>
      )}
    </div>
  );
}
