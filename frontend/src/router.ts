import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import Dashboard from './views/Dashboard.vue'

import PrintOps from './views/PrintOps.vue'
import Diagnosis from './views/Diagnosis.vue'
import Repair from './views/Repair.vue'
import DriverLibrary from './views/DriverLibrary.vue'
import Settings from './views/Settings.vue'
import Toolbox from './views/Toolbox.vue'
import ToolboxPro from './views/ToolboxPro.vue'
import Knowledge from './views/Knowledge.vue'
import ShareWizard from './views/ShareWizard.vue'
import ShareRepair from './views/ShareRepair.vue'
import UncMap from './views/UncMap.vue'
import PrintStudio from './views/PrintStudio.vue'
import PrintCheckup from './views/PrintCheckup.vue'
import SystemCheckup from './views/SystemCheckup.vue'
import PrinterAdvanced from './views/PrinterAdvanced.vue'
import ManualLibrary from './views/ManualLibrary.vue'
import Evidence from './views/Evidence.vue'
import AiAnalysis from './views/AiAnalysis.vue'
import Snapshots from './views/Snapshots.vue'
import CloudPrint from './views/CloudPrint.vue'
import ExternalTools from './views/ExternalTools.vue'
import ScanStudio from './views/ScanStudio.vue'
import Experience from './views/Experience.vue'
import RemoteHosts from './views/RemoteHosts.vue'

const routes: RouteRecordRaw[] = [
  { path: '/', name: 'dashboard', component: Dashboard, meta: { title: '工作台', subtitle: '本机打印环境概览与快捷入口', domain: '概览' } },

  { path: '/print_studio', name: 'print_studio', component: PrintStudio, meta: { title: '打印工作台', subtitle: '本地/远程打印接入、虚拟打印机与批量打印', domain: '打印与驱动' } },
  { path: '/print_ops', name: 'print_ops', component: PrintOps, meta: { title: '打印运维', subtitle: '配置备份/还原、队列管理与资产报告', domain: '打印与驱动', parent: 'print_studio' } },
  { path: '/driver_library', name: 'driver_library', component: DriverLibrary, meta: { title: '驱动库', subtitle: '扫描本地驱动目录，按型号推荐', domain: '打印与驱动' } },
  { path: '/scan_studio', name: 'scan_studio', component: ScanStudio, meta: { title: '扫描工作室', subtitle: 'WIA 设备、扫描配置与扫描到文件夹', domain: '打印与驱动', parent: 'print_studio' } },

  { path: '/diagnosis', name: 'diagnosis', component: Diagnosis, meta: { title: '智能诊断', subtitle: '八层判定与证据链', domain: '诊断与修复' } },
  { path: '/checkup', name: 'checkup', component: PrintCheckup, meta: { title: '打印体检', subtitle: '本地打印 / 依赖服务 / 驱动闭环', domain: '诊断与修复', parent: 'diagnosis' } },
  { path: '/system_checkup', name: 'system_checkup', component: SystemCheckup, meta: { title: '系统体检', subtitle: '端口矩阵 / 服务健康 / 蓝屏与日志', domain: '诊断与修复', parent: 'diagnosis' } },
  { path: '/printer_advanced', name: 'printer_advanced', component: PrinterAdvanced, meta: { title: '打印机高级配置', subtitle: '端口 / 策略 / 队列 / ACL / 处理器', domain: '诊断与修复', parent: 'diagnosis' } },
  { path: '/evidence', name: 'evidence', component: Evidence, meta: { title: '诊断证据', subtitle: '分层结论与该层原始值', domain: '诊断与修复', parent: 'diagnosis' } },
  { path: '/ai_analysis', name: 'ai_analysis', component: AiAnalysis, meta: { title: 'AI 分析', subtitle: '根因假设与维修建议，仅供人工判断', domain: '诊断与修复', parent: 'diagnosis' } },
  { path: '/repair', name: 'repair', component: Repair, meta: { title: '智能修复', subtitle: '白名单动作与逐项确认', domain: '诊断与修复' } },
  { path: '/snapshots', name: 'snapshots', component: Snapshots, meta: { title: '快照管理', subtitle: '注册表 / 服务 / 网络配置的回滚点', domain: '诊断与修复', parent: 'repair' } },

  { path: '/toolbox', name: 'toolbox', component: Toolbox, meta: { title: '实用工具箱', subtitle: '打印环境维护与检测工具', domain: '工具与知识' } },
  { path: '/toolbox_pro', name: 'toolbox_pro', component: ToolboxPro, meta: { title: '工具箱增强', subtitle: '二维码 / PDF 文本 / WLAN / 激活 / 右键菜单 / 定时关机', domain: '工具与知识', parent: 'toolbox' } },
  { path: '/cloud_print', name: 'cloud_print', component: CloudPrint, meta: { title: '云打印方案', subtitle: '方案入口与局域网静默打印服务', domain: '工具与知识', parent: 'toolbox' } },
  { path: '/external_tools', name: 'external_tools', component: ExternalTools, meta: { title: '外部工具', subtitle: '登记并启动第三方程序', domain: '工具与知识', parent: 'toolbox' } },
  { path: '/knowledge', name: 'knowledge', component: Knowledge, meta: { title: '知识库', subtitle: '错误码、维修手册与故障决策树', domain: '工具与知识' } },
  { path: '/manual_library', name: 'manual_library', component: ManualLibrary, meta: { title: '维修手册库', subtitle: '按品牌浏览手册，抽取 PDF 文本草稿', domain: '工具与知识', parent: 'knowledge' } },
  { path: '/experience', name: 'experience', component: Experience, meta: { title: '经验库', subtitle: '自动建案、相似案例与自学习规则', domain: '工具与知识', parent: 'knowledge' } },
  { path: '/remote_hosts', name: 'remote_hosts', component: RemoteHosts, meta: { title: '远程运维', subtitle: 'WinRM 多机诊断、服务/进程管控与资产盘点', domain: '共享与系统' } },

  { path: '/share_wizard', name: 'share_wizard', component: ShareWizard, meta: { title: '共享映射', subtitle: '主机/客户机共享专项', domain: '共享与系统' } },
  { path: '/share_repair', name: 'share_repair', component: ShareRepair, meta: { title: '打印机共享专项修复', subtitle: 'Win7/Win10-11 差异化修复向导', domain: '共享与系统', parent: 'share_wizard' } },
  { path: '/unc_map', name: 'unc_map', component: UncMap, meta: { title: 'UNC 映射', subtitle: '共享打印机 Local Port 映射', domain: '共享与系统', parent: 'share_wizard' } },
  { path: '/settings', name: 'settings', component: Settings, meta: { title: '系统设置', subtitle: 'AI 引擎与界面主题', domain: '共享与系统' } },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
