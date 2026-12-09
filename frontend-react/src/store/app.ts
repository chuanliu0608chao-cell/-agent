import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

export interface StoredMessage {
  role: 'user' | 'assistant' | 'error'
  content: string
}

export interface Session {
  id: string
  title: string
  at: number
  messages: StoredMessage[]
}

interface AppState {
  theme: 'light' | 'dark'
  contextOpen: boolean
  paletteOpen: boolean
  sidebarOpen: boolean
  newChatTick: number
  sessions: Session[]
  setTheme: (theme: 'light' | 'dark') => void
  toggleTheme: () => void
  setContextOpen: (open: boolean) => void
  setPaletteOpen: (open: boolean) => void
  setSidebarOpen: (open: boolean) => void
  requestNewChat: () => void
  addSession: (session: Session) => void
  removeSession: (id: string) => void
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      theme: 'light',
      contextOpen: true,
      paletteOpen: false,
      sidebarOpen: false,
      newChatTick: 0,
      sessions: [],
      setTheme: (theme) => set({ theme }),
      toggleTheme: () => set({ theme: get().theme === 'dark' ? 'light' : 'dark' }),
      setContextOpen: (contextOpen) => set({ contextOpen }),
      setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
      setSidebarOpen: (sidebarOpen) => set({ sidebarOpen }),
      requestNewChat: () => set({ newChatTick: get().newChatTick + 1 }),
      addSession: (session) =>
        set({ sessions: [session, ...get().sessions.filter((item) => item.id !== session.id)].slice(0, 30) }),
      removeSession: (id) => set({ sessions: get().sessions.filter((item) => item.id !== id) }),
    }),
    {
      name: 'printer-agent-ui',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ theme: state.theme, sessions: state.sessions, contextOpen: state.contextOpen }),
    },
  ),
)
