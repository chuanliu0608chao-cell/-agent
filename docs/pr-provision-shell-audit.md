# PR 留档：预置分发、命令直执、配置审计与 .pyc 同步检测

> 留档用，不是仓库的正式文档。PR 没建成（这台机器没有 `gh` CLI，也没有 GitHub API 令牌），
> 下面是准备好的标题与正文，手动粘到 GitHub 即可。
>
> 建 PR 链接：<https://github.com/chuanliu0608chao-cell/-agent/pull/new/feature/provision-shell-audit>
>
> - 分支：`feature/provision-shell-audit` → `main`
> - 提交：`6852dd5` — 45 files changed, 4820 insertions(+), 40 deletions(-)
> - 建 PR 当天状态：分支已推到 `origin`，`main` 仍在 `6abfecc`，工作区干净

---

## 标题

```
预置分发、命令直执、配置审计与 .pyc 同步检测
```

## 正文

```markdown
## 做了什么

**分发版预置**（`core/provision.py`、`tools/make_provision.py`）
`provision.json` 打进 exe，模型 key 预置好，模型配置入口锁在超级管理员口令后面。
预置 key 不写进对方机器的 `config.json`；只认打进包里的那份，exe 同级的 `provision.json` 不读。
口令只存 PBKDF2 哈希（20 万轮），解锁状态只在进程内存，连错 5 次冷却 60 秒。

> 预置 key 只是混淆不是加密，拿到 exe 的人一定能还原出来——请用可吊销、有限额的 key。

**命令直执**（`core/shell_exec.py`）
默认关闭，要超级管理员口令才能打开；一律不提权。
灾难性命令直接拒绝且不给确认弹窗；其余弹窗显示完整命令原文并要求输入 `CONFIRM`。
审计只记命令摘要与脱敏后命令，不记密码。

**配置变更审计**（`core/config_audit.py`）
`save_config` 对比磁盘旧配置，记哪个键变了，写 `logs/config_audit.jsonl`。
凭据类键只记 `changed`，不记新旧值。审计写失败不影响配置保存。

**.pyc/.py 不同步检测**（`tools/check_pyc_sync.py`）
比对归一化签名，忽略行号/偏移漂移，区分已被加载层覆盖的差异。
第一次跑就抓到两个真 bug，**本 PR 未修**：

| 方法 | 源码有 | 运行期实际 |
|---|---|---|
| `run_diagnosis` | `root_causes`、`changes` | 两个字段都没有 |
| `get_theme` | 回落 `DEFAULT_THEME="dopamine"` | 返回 `light` |

**其它**
智能体优先用工具、工具够不着的走模型自身知识；系统提示注入当前日期。
新增 6 个排障技能；`load_skill` 平局改为按最长命中触发词决胜。
文档：`docs/架构总览.md`。

## 测试

1145 passed, 2 skipped, **1 failed**

已知失败：`test_shell_exec.py` 的 `Remove-Item -Recurse C:\Users\Public\tmp` 被 `\users\` 递归删除规则拦截。
放宽该规则等于给命令直执开口子，等确认后再动。

🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## 当时为什么没建成

- `gh` CLI 未安装（`gh: command not found`，常见安装路径也没有）
- `GITHUB_TOKEN` / `GH_TOKEN` 均未设置
- git 凭据助手是 Croli 的 `git-credential-croli.bat`，只管 push 认证，不是 GitHub API 令牌

没有从凭据助手里取 token 去调 API——那会绕过用户设的凭据边界。

要自动化建 PR：`winget install --id GitHub.cli` 后 `gh auth login`，再用 `gh pr create`。
