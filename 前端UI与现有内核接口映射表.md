# 前端 UI 与现有内核接口映射表

**版本**：v1.0  
**基线**：源代码审计结果 (2026-11-10)  
**目的**：明确新 UI 页面与现有后端模块的调用关系，确定可复用接口、需适配接口、禁止修改接口  

---

## 一、映射总览

| UI 页面 | 核心后端模块 | 主要调用函数/类 | 数据流向 | 适配层需求 |
|---------|--------------|-----------------|----------|------------|
| 工作台 | `core.collectors`, `core.analyzers`, `core.models` | `collect_all()`, `analyze_layers()`, `DiagnosisData` | 诊断数据 → 统计卡片 + 八层列表 | 需 `DashboardAdapter` 聚合统计 |
| 智能诊断 | `core.collectors`, `core.analyzers` | `collect_all()`, `analyze_layers()` | 配置 → 后台采集 → 进度回调 → 结果 | 需 `DiagnosisRunner` 封装线程+进度 |
| 诊断证据 | `core.models`, `core.analyzers` | `LayerResult`, `DiagnosisData.to_dict()` | 选中层 → 详情渲染 + JSON Viewer | 需 `EvidenceFormatter` 格式化 |
| 智能修复 | `core.actions`, `core.elevation`, `core.snapshot` | `list_all_actions()`, `run_elevated_action()`, `create_snapshot()` | 动作卡片 → 执行 → 验证结果回填 | 需 `ActionExecutor` 统一执行流程 |
| 错误码库 | `core.knowledge`, `core.actions` | `ERROR_CODE_KB`, `match_error_code()`, `get_action_by_id()` | 搜索 → 匹配 → 可执行性判断 → 跳转 | 需 `KnowledgeResolver` 关联动作 |
| 故障决策树 | `core.decision_tree` | `DECISION_TREE`, `build_recommendations()` | 问答导航 → 结论 → 建议映射动作 | 直接复用，无适配 |
| 共享映射 | `core.unc`, `core.elevation`, `core.collectors` | `run_elevated_unc()`, `run_ps()` (驱动列表) | 向导输入 → 消毒 → 提权执行 → 结果 | 需 `UncWizardController` 管理步骤 |
| AI 分析 | `ai.engine`, `core.models` | `AIEngine.analyze()`, `AIEngine.test_connection()` | 证据摘要 + 错误码 → AI → 结果渲染 | 需 `AIAnalysisPresenter` 组装证据 |
| 系统设置 | `config`, `ai.engine` | `get_ai_config()`, `set_ai_config()`, `AIEngine.test_connection()` | 表单 ↔ 配置文件 | 直接复用，无适配 |

---

## 二、详细接口契约

### 2.1 诊断流程接口

#### `core.collectors.collect_all(role: str, target: str) -> DiagnosisData`
| 参数 | 类型 | 说明 | UI 来源 |
|------|------|------|---------|
| `role` | str | "printer_host" / "client" / "local" / "unknown" | 角色单选框 |
| `target` | str | `\\HOST\Printer` 格式，可空 | 目标输入框 |

**返回 `DiagnosisData` 关键字段**：
```python
@dataclass
class DiagnosisData:
    timestamp: str              # "2026-11-10 14:30:22"
    role: str                   # 同入参
    system: Dict                # {os, build, arch, computer_name, domain}
    spooler: Dict               # {status, start_mode, path, dependencies{svc:{status,start_mode}}}
    printers: List[Dict]        # [{Name, DriverName, PortName, Shared, ShareName}, ...]
    drivers: List[Dict]         # [{Name, Manufacturer, MajorVersion, PrinterEnvironment}, ...]
    ports: List[Dict]           # [{Name, Description, PrinterHostAddress, PortNumber}, ...]
    jobs: List[Dict]            # [{PrinterName, Id, DocumentName, JobStatus, Size}, ...]
    network: Dict               # {Name, NetworkCategory, IPv4Connectivity, InterfaceIndex}
    firewall: Dict              # {display_group, enabled_count}
    discovery: Dict             # {svc: {status, start_mode}, ...}
    registry: Dict              # {RpcAuthnLevelPrivacyEnabled, RestrictDriverInstallationToAdministrators, Spooler_DependOnService, HKCU_Connections}
    smb: Dict                   # {client:{...}, server:{...}}
    events: List[Dict]          # PrintService/Admin 最近 15 条
    target_probe: Optional[Dict] # {host, dns_resolution, tcp445, tcp135, share_namespace}
    layers: List[LayerResult]   # 由 analyze_layers 回填
```

#### `core.analyzers.analyze_layers(data: DiagnosisData) -> List[LayerResult]`
**LayerResult 结构**：
```python
@dataclass
class LayerResult:
    name: str           # "1. Spooler 服务" / "5. 网络配置" ...
    verdict: str        # "PASS" / "WARN" / "FAIL" / "UNKNOWN"
    detail: str         # 人可读说明
    evidence_ids: List[str]  # 关联证据 ID (当前版本未填充，留空)
```

**8 层固定顺序与判定逻辑**（不可修改）：
| 序号 | 层名 | 判定依据 | PASS 条件 | FAIL 条件 | WARN 条件 |
|------|------|----------|-----------|-----------|-----------|
| 1 | Spooler 服务 | `data.spooler.status` | "Running" | "Stopped" | 其他 |
| 2 | 依赖服务 | `data.spooler.dependencies[svc].status` | 全部 Running | 任一 Stopped | — |
| 3 | 打印机清单 | `len(data.printers)` | >0 | — | ==0 |
| 4 | 驱动 | `len(data.drivers)` | >0 | — | ==0 |
| 5 | 网络配置 | `data.network.NetworkCategory` | Private/Domain/专用/域 | Public/公用/0 | 其他 |
| 6 | 防火墙规则 | `data.firewall.enabled_count` | ≥1 | ==0 | — |
| 7 | 网络发现 | `data.discovery[svc].status` | 全部 Running | 任一 Stopped | — |
| 8 | 注册表策略 | `data.registry` 两键值 | 均非 "1" | — | 任一 == "1" |

---

### 2.2 修复动作接口

#### `core.actions` 数据结构（只读，UI 直接渲染）

```python
SAFE_ACTIONS = [  # 6 个，risk="low"
    {"id": "restart_spooler", "name": "重启 Print Spooler 服务", "risk": "low",
     "description": "...", "command": "...", "verify": "...", 
     "verify_expected": "Running", "reversible": True, "requires_elevation": True},
    {"id": "clear_queue", "name": "清空打印队列", "risk": "low",
     "verify_expected": "0", "reversible": False, "requires_elevation": True},
    {"id": "clear_queue_and_restart", "name": "清队列 + 重启 Spooler", "risk": "low",
     "verify_expected": "Running", "reversible": True, "requires_elevation": True},
    {"id": "enable_discovery", "name": "启动网络发现服务", "risk": "low",
     "verify_expected": "4", "reversible": True, "requires_elevation": True},
    {"id": "enable_firewall_rules", "name": "启用文件和打印机共享防火墙规则", "risk": "low",
     "verify_expected_min": "1", "reversible": True, "requires_elevation": True},
    {"id": "set_network_private", "name": "网络改为专用", "risk": "low",
     "verify_expected": "Private", "reversible": True, "requires_elevation": True},
]

MEDIUM_ACTIONS = [  # 1 个，risk="medium"
    {"id": "clear_ghost_connections", "name": "清除 HKCU 残留打印机连接", "risk": "medium",
     "verify_expected": "0", "reversible": False, "requires_elevation": False},
]

HIGH_ACTIONS = [  # 1 个，risk="high"
    {"id": "set_rpc_auth_level", "name": "调整 RPC 认证等级（修复 0x11b）", "risk": "high",
     "verify_expected": "0", "reversible": True, "requires_elevation": True,
     "security_impact": "降低 RPC 认证要求，仅建议临时使用"},
]
```

#### `core.elevation.run_elevated_action(action_id: str) -> dict`
**返回值**：
```python
{
    "ok": True/False,
    "action_id": "...",
    "name": "...",
    "result": "PowerShell 执行输出 (截断 300 字符)",
    "verify": "✅ 验证通过: Running / ⚠️ 验证未达预期 / 错误信息",
    "snapshot_id": "snap_20261110_143022" 或 None,
    "error": "仅 ok=False 时存在"
}
```

#### `core.elevation.run_elevated_unc(host, share, driver, printer_name) -> dict`
**返回值**：
```python
{
    "ok": True/False,
    "unc_path": "\\\\host\\share",
    "port": "端口创建成功/失败详情",
    "printer": "打印机创建成功/失败详情",
    "snapshot_id": "snap_...",
    "message": "映射完成 / 映射未完全成功",
    "error": "仅 ok=False 时存在"
}
```

---

### 2.3 快照接口

#### `core.snapshot.create_snapshot(reason: str) -> (snapshot_id: str, path: str)`
#### `core.snapshot.list_snapshots() -> List[dict]`
**每项结构**：
```python
{
    "snapshot_id": "snap_20261110_143022",
    "created_at": "2026-11-10T14:30:22.123456",
    "reason": "手动创建 / UNC映射: \\\\host\\share / Helper执行: 动作名",
    "services_state": {"Spooler": {...}, "RPCSS": {...}, ...},  # 9 服务
    "net_profile": "Get-NetConnectionProfile JSON 字符串"
}
```
#### `core.snapshot.restore_snapshot(snapshot_id: str) -> (ok: bool, msg: str)`

**⚠️ 回滚边界（UI 必须展示）**：
- ✅ 覆盖：5 注册表键、9 服务状态/启动类型、网络配置类别
- ❌ 不覆盖：打印队列作业、已安装驱动、打印机对象、打印机端口、防火墙规则启用状态
- 相关动作：`clear_queue`(不可逆)、`clear_ghost_connections`(不可逆)、UNC 映射(新建对象) — **无法完整回滚**

---

### 2.4 错误码知识库接口

#### `core.knowledge.ERROR_CODE_KB` — 19 组，每组结构：
```python
{
    "code": "0x0000011b",
    "aliases": ["0x11b", "11b"],
    "scene": "A-共享打印",
    "root_cause": "CVE-2021-1678 后 RPC 认证等级提升...",
    "checks": ["RpcAuthnLevelPrivacyEnabled 注册表值", "系统补丁版本", "主机/客户机版本差"],
    "action": "Compatibility 级：临时调整 RPC 认证策略（需二次确认 + 快照）",
    "risk": "high",
    "action_id": "set_rpc_auth_level"  # 或不存在的 ID
}
```

#### `core.knowledge.match_error_code(code_input: str) -> List[dict]`
- 支持主码、别名、中文关键词模糊匹配
- 返回匹配的完整条目列表

#### **可执行性判断规则（UI 逻辑）**：
```python
def is_action_executable(item: dict) -> bool:
    aid = item.get("action_id")
    if not aid:
        return False
    from core.actions import get_action_by_id
    return get_action_by_id(aid) is not None
```
**现状**：19 组中 7 组可执行（有对应白名单动作），12 组仅文本建议

---

### 2.5 决策树接口

#### `core.decision_tree.DECISION_TREE` — 15 节点字典
```python
{
    "start": {"title": "...", "question": "...", "yes": "power_check", "no": "conclusion_power"},
    "power_check": {"title": "...", "question": "...", "yes": "conclusion_paper", "no": "network_check"},
    ...
    "conclusion_power": {"title": "...", "question": "...", "is_conclusion": True},
    ...
}
```
#### `core.decision_tree.build_recommendations(role: str, layers: List[LayerResult]) -> List[dict]`
**返回项结构**：
```python
{
    "step": "5. 网络配置：当前网络为【公用】...",
    "verdict": "FAIL",
    "layer": "5. 网络配置",
    "action_id": "set_network_private",  # 或 None
    "action_name": "网络改为专用"          # 或 ""
}
```

---

### 2.6 AI 引擎接口

#### `ai.engine.AIEngine`
```python
engine = AIEngine()  # 自动读取 config.json
text = engine.analyze(diagnosis_data: DiagnosisData, error_code: str = "") -> str
ok, msg = engine.test_connection() -> (bool, str)
```

**内部配置键** (`config.json` → `ai` 节点)：
```json
{
  "mode": "offline|cloud",
  "api_key": "",
  "base_url": "https://apihub.agnes-ai.com/v1",
  "model": "agnes-2.5-flash",
  "ollama_url": "http://localhost:11434",
  "ollama_model": "llama3.2"
}
```

**提交给模型的证据摘要**（`_build_prompt` 生成）：
```json
{
  "system": {...},
  "spooler": {...},
  "printers_count": 3,
  "network": {...},
  "firewall": {...},
  "registry": {...},
  "smb": {...},
  "layers": [{"name": "...", "verdict": "...", "detail": "..."}, ...]
}
```

---

### 2.7 UNC 映射接口

#### `core.unc.map_unc(host, share, driver, printer_name) -> dict`
- 内部调用 `_safe_arg()` 消毒：正则 `^[A-Za-z0-9.\-_ ]+$`
- 自动创建快照（reason: `UNC映射: \\host\share`）
- 执行 `Add-PrinterPort` + `Add-Printer` (需提权)

#### `core.elevation.run_elevated_unc(...)` — 见 2.2

---

### 2.8 配置接口

#### `config.get_ai_config() -> dict` — 返回上述 ai 节点
#### `config.set_ai_config(ai_config: dict)` — 深度合并保存
#### `config.get_config_path() -> str` — 返回配置文件绝对路径

---

### 2.9 报告导出接口

#### `ui.report.export_html_report(data: DiagnosisData, layers: List[LayerResult], filepath: str)`
- 生成深色主题 HTML，含分层结论表、已安装打印机列表

---

## 三、UI 适配层设计（新增模块）

为保持后端零修改，新增以下适配器（放入 `ui/adapters/`）：

| 适配器 | 职责 | 对应页面 |
|--------|------|----------|
| `DashboardAdapter` | 聚合诊断数据 → 统计数(PASS/WARN/FAIL/UNKNOWN)、八层卡片数据 | DashboardPage |
| `DiagnosisRunner` | 封装后台线程、5阶段进度回调、异常捕获、结果回传 | DiagnosisPage |
| `EvidenceFormatter` | `LayerResult` + `DiagnosisData` → 详情文本、关联建议动作、JSON 片段 | EvidencePage |
| `ActionExecutor` | 统一执行流程：确认对话框 → 提权 → 验证解析 → 结果回填卡片 → 状态栏更新 | RepairCenterPage |
| `KnowledgeResolver` | `match_error_code` + `get_action_by_id` → 可执行性标记 + 跳转动作 ID | KnowledgePage |
| `UncWizardController` | 管理 3 步状态、实时预检(ping)、输入消毒、确认页数据组装 | UncMappingPage |
| `AIAnalysisPresenter` | 组装证据摘要、调用 AI、解析返回文本为结构化段落(根因/证据/建议/确认) | AIAnalysisPage |

**适配器接口示例**：
```python
# ui/adapters/action_executor.py
class ActionExecutor:
    def __init__(self, app):  # app: MainWindow 实例，用于状态栏、对话框
        self.app = app
    
    def execute(self, action: dict, on_result: Callable[[dict], None]):
        """action: core.actions 返回的字典"""
        # 1. 高风险/不可逆 → 确认对话框
        # 2. 状态栏 "执行中..."
        # 3. 后台线程 run_elevated_action(action["id"])
        # 4. 解析结果，回调 on_result(result_dict)
        #    result_dict 包含: ok, verify, snapshot_id, error, duration
```

---

## 四、禁止修改的后端接口（红线）

| 模块 | 禁止事项 | 原因 |
|------|----------|------|
| `core.collectors` | 修改 PS 命令、合并块结构、采集字段 | 影响诊断准确性、破坏 5 块性能优化 |
| `core.analyzers` | 修改 8 层判定条件、verdict 值、层顺序 | 破坏知识库/决策树/修复匹配的关联 |
| `core.actions` | 修改 8 个动作的 command/verify/verify_expected/risk/reversible | 破坏白名单安全模型、Helper 验证逻辑 |
| `core.elevation` | 修改提权协议、Helper 通信格式、参数结构 | 导致 Helper 执行失败、安全边界失效 |
| `core.snapshot` | 修改注册表键列表、服务列表、存储格式、还原逻辑 | 导致已有快照无法还原、回滚失效 |
| `core.unc` | 修改消毒正则、映射命令、快照创建时机 | 安全注入风险、映射失败 |
| `core.knowledge` | 修改 19 组错误码的 code/aliases/action_id/risk | 破坏搜索匹配、动作关联 |
| `core.decision_tree` | 修改 15 节点结构、build_recommendations 映射表 | 破坏问答流程、建议生成 |
| `ai.engine` | 修改 prompt 模板、API 调用方式、连接测试逻辑 | 破坏 AI 分析质量、云端/本地切换 |
| `config` | 修改配置键名、文件路径、加密方式 | 破坏配置迁移兼容性 |
| `elevated_helper` | 修改参数解析、执行入口、返回 JSON 结构 | 导致主程序无法解析结果 |

---

## 五、可直接复用的现有 UI 代码（迁移而非重写）

| 现有代码 | 迁移目标 | 修改量 |
|----------|----------|--------|
| `ui.themes.COLORS` + `apply_theme()` | `ui/theme.py` 统一入口 | 0（直接复用） |
| `ui.effects.BootSequence`/`WindowFade`/`StatusLights` | `MainWindow.__init__` 集成 | 少量胶水代码 |
| `ui.report.export_html_report` | `DashboardPage`/`EvidencePage` 导出按钮 | 0 |
| `main_window._render_layer_cards` 卡片渲染逻辑 | `components.Card` + `DashboardAdapter` | 重构为组件化 |
| `main_window.show_error_code_dialog` 搜索/匹配逻辑 | `KnowledgeResolver` + `KnowledgePage` | 提取为适配器 |
| `main_window.show_decision_tree` 问答状态机 | `DecisionTreePage` 直接复用 | 迁移到页面类 |
| `main_window.show_unc_port_wizard` 3 步向导 | `UncWizardController` + `UncMappingPage` | 状态机提取为控制器 |
| `main_window.show_ai_settings` 表单逻辑 | `SettingsPage` (AI 设置标签) | 迁移到页面类 |
| `main_window._build_fix_tab` 两栏动作列表 | `ActionCard` 组件 + `RepairCenterPage` | 重构为卡片网格 |

---

## 六、数据流向图（核心路径）

```
用户操作
    │
    ▼
┌─────────────────────────────────────┐
│  UI 页面 (Page Class)                │
│  - 事件绑定、状态管理、布局渲染       │
└──────────────┬──────────────────────┘
               │ 调用适配器
               ▼
┌─────────────────────────────────────┐
│  UI 适配器 (Adapter/Controller)      │
│  - 组装参数、管理异步、结果转换       │
└──────────────┬──────────────────────┘
               │ 调用后端接口
               ▼
┌─────────────────────────────────────┐
│  核心后端模块                        │
│  core.collectors / analyzers         │
│  core.actions / elevation            │
│  core.snapshot / unc                 │
│  core.knowledge / decision_tree      │
│  ai.engine / config                  │
└──────────────┬──────────────────────┘
               │ 返回数据类/字典
               ▼
┌─────────────────────────────────────┐
│  适配器 → 页面状态更新 → 组件重渲染    │
└─────────────────────────────────────┘
```

---

## 七、验收检查清单（接口层面）

| # | 检查项 | 验收方式 |
|---|--------|----------|
| 1 | `collect_all` 入参 `role`/`target` 正确透传 | 选择不同角色、填目标 → 诊断数据 `role`/`target_probe` 正确 |
| 2 | `analyze_layers` 返回 8 个 `LayerResult`，verdict 仅 PASS/WARN/FAIL/UNKNOWN | 断言 `len(layers)==8` 且 `set(l.verdict for l in layers) <= {"PASS","WARN","FAIL","UNKNOWN"}` |
| 3 | `list_all_actions()` 返回 8 个动作，字段完整 | 断言字段 `id/name/risk/description/command/verify/verify_expected/reversible/requires_elevation` 全存在 |
| 4 | `run_elevated_action` 返回结构含 `ok/verify/snapshot_id` | 执行任一低风险动作 → 结果卡片显示验证文本、快照 ID |
| 5 | `run_elevated_unc` 返回 `unc_path/port/printer/snapshot_id` | UNC 向导完成 → 确认页显示完整信息 |
| 6 | `create_snapshot`/`list_snapshots`/`restore_snapshot` 闭环 | 创建 → 列表可见 → 还原 → 提示恢复注册表/服务/网络 |
| 7 | `match_error_code` 模糊匹配 + `get_action_by_id` 可执行性判断 | 搜索 "0x11b" → 显示 ✅ 可执行；搜索 "0xbc4" → 显示 📝 仅建议 |
| 8 | `DECISION_TREE` 15 节点完整导航，`build_recommendations` 映射动作 | 走完问答 → 结论页显示关联动作名 |
| 9 | `AIEngine.analyze` 接收 `DiagnosisData` + `error_code` 返回中文文本 | 诊断后点 AI 分析 → 右侧显示结构化分析 |
| 10 | `config.get_ai_config`/`set_ai_config` 双向绑定 | 设置页修改保存 → 重启程序配置保留 |

---

**此映射表作为 UI 实施阶段的接口基线，任何后端接口变更必须同步更新此文档。**