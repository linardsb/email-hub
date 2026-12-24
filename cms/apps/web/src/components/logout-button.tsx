"use client";

import { toast } from "sonner";
import { LogOut } from "@/components/icons";
import { logOut } from "@/lib/auth-fetch";

export function LogoutButton() {
  async function handleClick() {
    try {
      await logOut();
    } catch {
      toast.error("Logout failed. You are still signed in.");
    }
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      className="text-sidebar-text hover:text-sidebar-text-active flex items-center gap-3 text-sm transition-colors"
    >
      <LogOut className="h-5 w-5" />
      Logout
    </button>
  );
}
