import { useEffect, useRef } from "react";
import { Upload } from "lucide-react";
import { listen } from "@tauri-apps/api/event";

interface DropNotice {
  id: number;
  name: string;
  count: number;
}

export default function NativeDrop({ hint, disabled, hidden = false, onChoose }: {
  hint: string;
  action?: string;
  disabled: boolean;
  hidden?: boolean;
  onChoose: (drop: DropNotice) => void;
}) {
  const onChooseRef = useRef(onChoose);
  const disabledRef = useRef(disabled);
  onChooseRef.current = onChoose;
  disabledRef.current = disabled;

  useEffect(() => {
    let active = true;
    let unlisten: (() => void) | undefined;
    Promise.resolve(
      listen<DropNotice | null>("mediasist-archive-drop", ({ payload }) => {
        if (!active || !payload || disabledRef.current) return;
        onChooseRef.current(payload);
      }),
    ).then((unsubscribe) => {
      if (active) unlisten = unsubscribe;
      else unsubscribe?.();
    }).catch(() => { /* Manual file picking remains available. */ });
    return () => { active = false; unlisten?.(); };
  }, []);

  if (hidden) return null;

  return <div className="archive-drop">
    <Upload size={14} aria-hidden="true" />
    <p>{hint}</p>
  </div>;
}
