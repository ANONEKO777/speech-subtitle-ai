import extensions from "../../media-extensions.json";

const MEDIA = new RegExp(`\\.(${extensions.join("|")})$`, "i");

/** A dropped path with a media extension is a file. Any other is offered to the backend as a folder, which says if it is not one. */
export const classifyPath = (path: string): "file" | "folder" => (MEDIA.test(path) ? "file" : "folder");

export const baseName = (path: string): string => path.slice(Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")) + 1);
