import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TARGET } from "../../load";

const m: typeof import("./solution/widgets") = await import(`./${TARGET}/widgets.tsx`);

// Every query here is by role and accessible name: the same information a screen reader uses.

describe("<Tabs>", () => {
  const tabs = [
    { id: "profile", label: "Profile", content: <p>Profile settings</p> },
    { id: "security", label: "Security", content: <p>Security settings</p> },
    { id: "billing", label: "Billing", content: <p>Billing settings</p> },
  ];

  test("exposes tablist, tabs and the selected panel", () => {
    render(<m.Tabs label="Account" tabs={tabs} />);
    expect(screen.getByRole("tablist", { name: "Account" })).toBeInTheDocument();
    const all = screen.getAllByRole("tab");
    expect(all.map((t) => t.textContent)).toEqual(["Profile", "Security", "Billing"]);

    const profile = screen.getByRole("tab", { name: "Profile" });
    expect(profile).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Security" })).toHaveAttribute("aria-selected", "false");

    const panel = screen.getByRole("tabpanel"); // hidden panels are not in the accessibility tree
    expect(panel).toHaveTextContent("Profile settings");
    expect(panel).toHaveAccessibleName("Profile");
    expect(profile).toHaveAttribute("aria-controls", panel.id);
  });

  test("roving tabindex: Tab lands on the selected tab only", async () => {
    const user = userEvent.setup();
    render(
      <>
        <button>Before</button>
        <m.Tabs label="Account" tabs={tabs} />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "Before" }));
    await user.tab();
    expect(screen.getByRole("tab", { name: "Profile" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("tabpanel")).toHaveFocus(); // skipped Security and Billing
  });

  test("arrow keys move selection and focus, wrapping around; Home/End jump", async () => {
    const user = userEvent.setup();
    render(<m.Tabs label="Account" tabs={tabs} />);
    await user.click(screen.getByRole("tab", { name: "Profile" }));

    await user.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Security" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Security" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Security settings");

    await user.keyboard("{ArrowLeft}{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Billing" })).toHaveFocus(); // wrapped

    await user.keyboard("{Home}");
    expect(screen.getByRole("tab", { name: "Profile" })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "Billing" })).toHaveFocus();
  });

  test("clicking a tab selects it", async () => {
    const user = userEvent.setup();
    render(<m.Tabs label="Account" tabs={tabs} />);
    await user.click(screen.getByRole("tab", { name: "Billing" }));
    expect(screen.getByRole("tabpanel")).toHaveTextContent("Billing settings");
  });
});

describe("<ConfirmDialog>", () => {
  function setup() {
    const onConfirm = vi.fn();
    render(
      <m.ConfirmDialog
        triggerLabel="Delete account"
        title="Delete your account?"
        message="This cannot be undone."
        confirmLabel="Delete"
        onConfirm={onConfirm}
      />,
    );
    return { onConfirm, user: userEvent.setup() };
  }

  test("trigger is a button reachable by keyboard; Enter opens a labelled modal dialog", async () => {
    const { user } = setup();
    await user.tab();
    expect(screen.getByRole("button", { name: "Delete account" })).toHaveFocus();
    await user.keyboard("{Enter}");

    const dialog = screen.getByRole("dialog", { name: "Delete your account?" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAccessibleDescription("This cannot be undone.");
  });

  test("focus moves to Cancel on open and is trapped inside", async () => {
    const { user } = setup();
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    const cancel = screen.getByRole("button", { name: "Cancel" });
    const confirm = screen.getByRole("button", { name: "Delete" });
    expect(cancel).toHaveFocus();

    await user.tab();
    expect(confirm).toHaveFocus();
    await user.tab();
    expect(cancel).toHaveFocus(); // wrapped, did not escape to the page
    await user.tab({ shift: true });
    expect(confirm).toHaveFocus();
  });

  test("Escape closes and returns focus to the trigger", async () => {
    const { user, onConfirm } = setup();
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account" })).toHaveFocus();
    expect(onConfirm).not.toHaveBeenCalled();
  });

  test("Confirm calls onConfirm, closes, and returns focus", async () => {
    const { user, onConfirm } = setup();
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account" })).toHaveFocus();
  });
});
