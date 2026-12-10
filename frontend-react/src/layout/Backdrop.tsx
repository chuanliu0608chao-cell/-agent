import backdrop from '../assets/app_backdrop.jpg'

/**
 * 全屏底图 + 三团 CSS 流动光晕。
 * 固定在最底层（z-0），内容层 z-10 覆盖；不响应鼠标。
 */
export function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      <img
        src={backdrop}
        alt=""
        className="absolute inset-0 h-full w-full object-cover object-bottom opacity-[0.24] dark:opacity-[0.44]"
      />
      {/* 上下渐变遮罩：保证文字可读，同时露出底图 */}
      <div className="absolute inset-0 bg-gradient-to-b from-bg/10 via-bg/30 to-bg/65 dark:from-bg/20 dark:via-bg/45 dark:to-bg/80" />
      <div className="aurora-blob a" />
      <div className="aurora-blob b" />
      <div className="aurora-blob c" />
    </div>
  )
}
