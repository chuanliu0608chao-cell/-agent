/** 本机单机的问题清单。prompt 必须和 ai/desk.py 的话术对得上。 */

export interface DeskItem {
  id: string
  label: string
  hint: string
  prompt: string
  next?: { label: string; prompt: string }
}

export interface DeskGroup {
  id: string
  title: string
  items: DeskItem[]
}

export const DESK_GROUPS: DeskGroup[] = [
  {
    id: 'print',
    title: '打印',
    items: [
      { id: 'queue', label: '打印队列卡住', hint: '看打印服务、这台电脑上的打印机和队列', prompt: '打印机脱机，打印队列卡住' },
      { id: 'share', label: '共享报错 0x11b', hint: '看 WPP、老系统兼容、纸张和端口。这一步不改策略', prompt: '共享打印机报错 0x0000011b' },
      { id: 'hp1020', label: '连接惠普 1020', hint: '1020 没有网口，按这个型号给出连接步骤', prompt: '连接办公室的惠普 1020' },
      { id: 'install', label: '装新打印机', hint: '按型号匹配软件库里的驱动，并给出置信度', prompt: '新打印机装不上，帮我装驱动' },
      { id: 'scan', label: '扫描到电脑', hint: '看 SMB 扫描目录。柯尼卡触摸屏另说通讯录', prompt: '复合机扫描到电脑' },
      { id: 'konica', label: '柯尼卡通讯录', hint: '看本机 FTP 扫描目录，不改打印机地址', prompt: '柯尼卡扫描通讯录' },
    ],
  },
  {
    id: 'disk',
    title: '磁盘',
    items: [
      {
        id: 'slow',
        label: 'C 盘很卡',
        hint: '看容量、临时文件和浏览器缓存。这一步不删除',
        prompt: 'C盘满了，电脑很卡，先看看能清理多少',
        next: { label: '开始清理', prompt: '开始清理' },
      },
      { id: 'health', label: '磁盘健康', hint: '看每块盘还剩多少。读不到健康数据不等于硬盘坏了', prompt: '看看磁盘健康和分区情况' },
      { id: 'folders', label: '桌面改到 D 盘', hint: '先看桌面和下载现在在哪，不立刻移动', prompt: '把桌面和下载改到 D 盘，先看现在在哪' },
      { id: 'mango', label: '打开芒果盘', hint: '确认后才打开。扫描不改磁盘，清理要在芒果盘里勾选', prompt: '打开 MangoDisk' },
    ],
  },
  {
    id: 'pc',
    title: '电脑',
    items: [
      { id: 'bsod', label: '电脑蓝屏', hint: '查这台电脑上的蓝屏记录', prompt: '电脑蓝屏，帮我看看' },
      { id: 'net', label: '上不了网', hint: '看本机网络，并试一次能否上网', prompt: '这台电脑上不了网' },
      { id: 'bright', label: '屏幕亮度', hint: '读当前显示器亮度', prompt: '屏幕亮度现在是多少' },
      { id: 'overview', label: '看看这台电脑', hint: '看硬件概况和打印服务', prompt: '看看这台电脑什么情况' },
    ],
  },
  {
    id: 'soft',
    title: '软件',
    items: [
      { id: 'shelf', label: '找安装包', hint: '在软件库里搜，不编造路径', prompt: '软件库里找打印机驱动安装包' },
      { id: 'essentials', label: '新电脑必装', hint: '列出常用软件；库里有安装包就给出路径', prompt: '新电脑要装常用软件，先看本机软件库' },
    ],
  },
]

export const DESK_QUICK = DESK_GROUPS.flatMap((group) =>
  group.items.map((item) => ({ label: item.label, prompt: item.prompt })),
)
