import type { ReactNode } from "react";

/** Keep the unified archive toolbar outside its content card. */
export default function ArchiveSectionBody({ unified, children }: { unified?: boolean; children: ReactNode }) {
  return unified ? <div className="archive-section-body">{children}</div> : <>{children}</>;
}
