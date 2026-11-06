// Lesson 010: accessible tabs and a modal dialog (WAI-ARIA Authoring Practices patterns).
//
// These components WORK WITH A MOUSE but are unusable with a keyboard or screen reader:
// "div soup" with click handlers. Fix them so the tests (which query by role, like a
// screen reader would) pass. Keep the props as they are.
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
  // Hints: keep refs to the tab buttons so the keyboard handler can focus them,
  // and use useId() to build unique ids for aria-controls / aria-labelledby.
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const baseId = useId();

  function onKeyDown(e: KeyboardEvent<HTMLElement>) {
    // TODO: ArrowRight / ArrowLeft (wrapping), Home, End -> e.preventDefault(),
    // setSelected(next) and tabRefs.current[next]?.focus().
    void e;
  }

  // TODO: replace the divs: role="tablist" + aria-label; <button type="button" role="tab">
  // with id, aria-selected, aria-controls, tabIndex, ref, onKeyDown; and role="tabpanel"
  // panels (render all of them, with `hidden` on the unselected ones).
  void label;
  void tabRefs;
  void baseId;
  void onKeyDown;
  return (
    <div>
      <div className="tabs">
        {tabs.map((tab, i) => (
          <div key={tab.id} className={i === selected ? "tab active" : "tab"} onClick={() => setSelected(i)}>
            {tab.label}
          </div>
        ))}
      </div>
      <div className="panel">{tabs[selected]?.content}</div>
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
    // TODO: when `open` becomes true, focus the Cancel button.
  }, [open]);

  function close() {
    setOpen(false);
    // TODO: return focus to the trigger.
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    // TODO: Escape -> close(). Tab on the last button -> focus the first;
    // Shift+Tab on the first -> focus the last (e.preventDefault() in both cases).
    void e;
  }

  // TODO: use a real <button> for the trigger (with triggerRef); give the dialog its role,
  // aria-modal, aria-labelledby={titleId}, aria-describedby={messageId}, onKeyDown;
  // make Cancel / Confirm real buttons with refs.
  void triggerRef;
  void cancelRef;
  void confirmRef;
  void titleId;
  void messageId;
  void onKeyDown;
  return (
    <>
      <span className="link" onClick={() => setOpen(true)}>
        {triggerLabel}
      </span>
      {open && (
        <div className="backdrop">
          <div className="modal">
            <div className="title">{title}</div>
            <div>{message}</div>
            <div className="btn" onClick={close}>
              Cancel
            </div>
            <div
              className="btn"
              onClick={() => {
                onConfirm();
                close();
              }}
            >
              {confirmLabel}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
