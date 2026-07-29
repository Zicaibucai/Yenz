"use client";

import { create } from "zustand";

import type { User } from "../lib/types";

type AuthState = {
  user: User | null;
  workspaceId: string | null;
  role: string | null;
  setSession: (
    token: string,
    workspaceId: string,
    user: User,
    role?: string,
  ) => void;
  setProfile: (role: string) => void;
  hydrate: () => boolean;
  logout: () => void;
};

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  workspaceId: null,
  role: null,
  setSession: (token, workspaceId, user, role = "ADMIN") => {
    sessionStorage.setItem("yenz_token", token);
    sessionStorage.setItem("yenz_workspace", workspaceId);
    sessionStorage.setItem("yenz_user", JSON.stringify(user));
    set({ user, workspaceId, role });
  },
  setProfile: (role) => set({ role }),
  hydrate: () => {
    const token = sessionStorage.getItem("yenz_token");
    const workspaceId = sessionStorage.getItem("yenz_workspace");
    const rawUser = sessionStorage.getItem("yenz_user");
    if (!token || !workspaceId || !rawUser) return false;
    try {
      const user = JSON.parse(rawUser) as User;
      set({ user, workspaceId, role: "ADMIN" });
      return true;
    } catch {
      return false;
    }
  },
  logout: () => {
    sessionStorage.removeItem("yenz_token");
    sessionStorage.removeItem("yenz_workspace");
    sessionStorage.removeItem("yenz_user");
    set({ user: null, workspaceId: null, role: null });
  },
}));
