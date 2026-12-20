import type { CSSProperties } from "react";
import s from "../styles/app.module.css";

export function Icon({ name }: { name: string }) {
  return (
    <span
      className={s.icon}
      aria-hidden="true"
      style={{ maskImage: "url(/assets/" + name + ".svg)" } as CSSProperties}
    />
  );
}
