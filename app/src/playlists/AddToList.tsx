import { ListVideo, X } from "lucide-react";
import { useRef, useState } from "react";
import type { LibraryItem } from "../api/library";
import { useT } from "../i18n/I18nProvider";
import { useModalKeys } from "../rerun/useModalKeys";
import { NameForm } from "./NameForm";
import type { Playlists } from "./usePlaylists";
import "./playlists.css";

interface Props {
  readonly item: LibraryItem;
  readonly playlists: Playlists;
  readonly onClose: () => void;
}

/** Puts one library video in playlists or takes it out, one check box a list, and makes a new list with it. */
export function AddToList({ item, playlists, onClose }: Props) {
  const { t } = useT();
  const root = useRef<HTMLDivElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const keys = useModalKeys({ root, first: close, busy: false, onClose });
  /* a new form for each list made, so its box is empty again */
  const [made, setMade] = useState(0);
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label={t("playlist.addToTitle", { title: item.title })} data-testid="add-to-playlist" ref={root} tabIndex={-1} {...keys}>
      <div className="modal-card pl-dialog">
        <div className="overlay-head">
          <ListVideo className="icon" aria-hidden />
          <h2>{t("playlist.addToTitle", { title: item.title })}</h2>
          <button type="button" className="ghost icon-button" ref={close} aria-label={t("common.close")} data-testid="add-to-playlist-close" onClick={onClose}>
            <X className="icon" aria-hidden />
          </button>
        </div>
        {playlists.lists.length === 0 ? (
          <p className="pl-empty">{t("playlist.noLists")}</p>
        ) : (
          <ul className="pl-choices" data-testid="add-to-playlist-lists">
            {playlists.lists.map((list) => {
              const has = list.entries.some((e) => e.projectId === item.id);
              return (
                <li key={list.id}>
                  <label>
                    <input
                      type="checkbox"
                      data-testid={`add-to-playlist-${list.id}`}
                      checked={has}
                      onChange={() => (has ? playlists.drop(list.id, item.id) : playlists.add(list.id, item.id))}
                    />
                    <span className="pl-tile-name">{list.name}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        )}
        <NameForm
          key={made}
          others={playlists.lists.map((l) => l.name)}
          submit={t("playlist.new")}
          testid="add-to-playlist-new"
          onSubmit={async (name) => {
            const list = await playlists.create(name);
            playlists.add(list.id, item.id);
            setMade((n) => n + 1);
          }}
        />
      </div>
    </div>
  );
}
