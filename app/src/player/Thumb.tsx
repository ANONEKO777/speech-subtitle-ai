import { Film } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Backend } from "../api/client";
import { fetchThumbnail } from "../api/library";

/** A thumbnail made on first sight: the backend cuts it with ffmpeg, so only items on screen ask. */
export function Thumb({ backend, id }: { backend: Backend; id: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    const node = box.current;
    if (!node) return;
    let url: string | null = null;
    let alive = true;
    const watch = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting)) return;
      watch.disconnect();
      void fetchThumbnail(backend, id)
        .then((u) => {
          if (alive) setSrc((url = u));
          else if (u) URL.revokeObjectURL(u);
        })
        .catch(() => undefined);
    });
    watch.observe(node);
    return () => {
      alive = false;
      watch.disconnect();
      if (url) URL.revokeObjectURL(url);
    };
  }, [backend, id]);
  return (
    <div className="thumb" ref={box}>
      {src ? <img src={src} alt="" /> : <Film className="icon" aria-hidden />}
    </div>
  );
}
