export {}

declare global {
  interface Window {
    desktop?: {
      isElectron: boolean
      minimize: () => void
      toggleMaximize: () => void
      close: () => void
      onMaximizeChange: (cb: (value: boolean) => void) => () => void
    }
  }
}
