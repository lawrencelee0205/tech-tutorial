// Lesson 010: accessible tabs and a modal dialog (WAI-ARIA Authoring Practices patterns).
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

export type Tab = { id: string; label: string; content: ReactNode };

/**
 * Tabs pattern:
 *   - role="tablist" (with aria-label) containing role="tab" buttons
 *   - the selected tab has aria-selected="true"; each tab's aria-controls points at its panel
 *   - roving tabindex: only the selected tab is in the Tab order (tabIndex 0, others -1)
 *   - ArrowRight / ArrowLeft move to the next / previous tab (wrapping), Home / End to first / last;
 *     moving also selects it and moves focus there
 *   - role="tabpanel" with aria-labelledby its tab; unselected panels are `hidden`
 */
export function Tabs({ label, tabs }: { label: string; tabs: Tab[] }) {
  const [selected, setSelected] = useState(0);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const baseId = useId();

  function select(index: number) {
    setSelected(index);
    tabRefs.current[index]?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLButtonElement>) {
    const last = tabs.length - 1;
    const keyToIndex: Record<string, number> = {
      ArrowRight: selected === last ? 0 : selected + 1,
      ArrowLeft: selected === 0 ? last : selected - 1,
      Home: 0,
      End: last,
    };
    const next = keyToIndex[e.key];
    if (next === undefined) return;
    e.preventDefault(); // e.g. stop Home/End from scrolling the page
    select(next);
  }

  return (
    <div>
      <div role="tablist" aria-label={label}>
        {tabs.map((tab, i) => (
          <button
            key={tab.id}
            ref={(el) => {
              tabRefs.current[i] = el;
            }}
            type="button"
            role="tab"
            id={`${baseId}-tab-${tab.id}`}
            aria-selected={i === selected}
            aria-controls={`${baseId}-panel-${tab.id}`}
            tabIndex={i === selected ? 0 : -1}
            onClick={() => select(i)}
            onKeyDown={onKeyDown}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {tabs.map((tab, i) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`${baseId}-panel-${tab.id}`}
          aria-labelledby={`${baseId}-tab-${tab.id}`}
          tabIndex={0}
          hidden={i !== selected}
        >
          {tab.content}
        </div>
      ))}
    </div>
  );
}

/**
 * Modal confirm dialog:
 *   - a trigger <button> opens it
 *   - role="dialog", aria-modal="true", aria-labelledby the title, aria-describedby the message
 *   - on open, focus moves to the Cancel button (the safe choice for a destructive action)
 *   - Tab / Shift+Tab cycle inside the dialog (focus trap)
 *   - Escape or Cancel closes it; Confirm calls onConfirm and closes it
 *   - on close, focus returns to the trigger
 */
export function ConfirmDialog({
  triggerLabel,
  title,
  message,
  confirmLabel,
  onConfirm,
}: {
  triggerLabel: string;
  title: string;
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
}) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const messageId = useId();

  useEffect(() => {
    if (open) cancelRef.current?.focus();
  }, [open]);

  function close() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Tab") {
      // Only two focusable elements here; a general trap queries all focusable descendants.
      const first = cancelRef.current;
      const last = confirmRef.current;
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
    }
  }

  return (
    <>
      <button ref={triggerRef} type="button" onClick={() => setOpen(true)}>
        {triggerLabel}
      </button>
      {open && (
        <div className="backdrop">
          <div role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={messageId} onKeyDown={onKeyDown}>
            <h2 id={titleId}>{title}</h2>
            <p id={messageId}>{message}</p>
            <button ref={cancelRef} type="button" onClick={close}>
              Cancel
            </button>
            <button
              ref={confirmRef}
              type="button"
              onClick={() => {
                onConfirm();
                close();
              }}
            >
              {confirmLabel}
            </button>
          </div>
        </div>
      )}
    </>
  );
}
