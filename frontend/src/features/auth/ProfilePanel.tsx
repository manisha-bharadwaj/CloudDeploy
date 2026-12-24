import { useEffect, useRef, useState } from "react";

import type { AuthUser } from "../../services/auth";

type ProfilePanelProps = {
  user: AuthUser;
  busy: boolean;
  onOpenAccount: () => void;
  onLogout: () => Promise<void>;
};

export function ProfilePanel({
  user,
  busy,
  onOpenAccount,
  onLogout,
}: ProfilePanelProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleClickOutside(event: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    }
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleEscape);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleEscape);
    };
  }, [open]);

  const initial = (user.email.trim()[0] ?? "U").toUpperCase();

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="User menu"
        onClick={() => setOpen((current) => !current)}
        className="flex items-center gap-2 rounded-lg border border-[#E2E8F0] bg-white px-2 py-1.5 text-sm text-[#172033] transition hover:bg-[#F8FAFC] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
      >
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#EFF6FF] text-xs font-semibold text-[#1E40AF]">
          {initial}
        </span>
        <span className="hidden max-w-44 truncate text-xs font-medium text-[#172033] sm:inline">
          {user.email}
        </span>
        <svg
          className="h-3.5 w-3.5 text-[#64748B]"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M4 6l4 4 4-4"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open ? (
        <div
          role="menu"
          className="absolute right-0 z-40 mt-2 w-60 rounded-lg border border-[#E2E8F0] bg-white py-1 shadow-md"
        >
          <div className="border-b border-[#E2E8F0] px-3 py-2">
            <p className="truncate text-xs font-medium text-[#172033]">
              {user.email}
            </p>
            <p className="text-[11px] text-[#64748B]">Signed in</p>
          </div>
          <button
            role="menuitem"
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenAccount();
            }}
            className="flex w-full items-center px-3 py-2 text-left text-xs font-medium text-[#172033] transition hover:bg-[#F8FAFC]"
          >
            Account settings
          </button>
          <button
            role="menuitem"
            type="button"
            disabled={busy}
            onClick={() => {
              setOpen(false);
              void onLogout();
            }}
            className="flex w-full items-center border-t border-[#E2E8F0] px-3 py-2 text-left text-xs font-medium text-red-700 transition hover:bg-red-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? "Signing out…" : "Sign out"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
