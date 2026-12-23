# 授时 shoushi

单文件 CalDAV 日历闸：让智能体读写你自己的日历服务器。纯 Python 标准库，零依赖，CLI 与 MCP stdio 双形态。

轻量化复刻自 [langmail/caldav-mcp](https://github.com/langmail/caldav-mcp)（MIT，© Dominik Grusemann），无代码血缘，致谢上游。

## 出处与取舍

上游是 TypeScript 全功能 CalDAV MCP（约 1.4 万行，多账户、循环事件展开、提醒、与会者调度、HTTP 传输、Docker）。授时提炼其中最常用的读写子集：

| 能力 | 上游 | 授时 |
| --- | --- | --- |
| 列日历 / 列事件 / 列任务 | ✅ | ✅ |
| 新建 / 删除事件 | ✅ | ✅ |
| 多账户、循环事件展开、提醒、与会者 | ✅ | 不保留 |
| Google Calendar | ❌（OAuth） | ❌（同口径） |
| 依赖 | Node 20 + 4 个 npm 包 | Python 3.8+ 纯标准库 |

## 配置

环境变量（与上游同名同义）：

```bash
export CALDAV_BASE_URL="https://你的服务器/remote.php/dav"
export CALDAV_USERNAME="用户名"
export CALDAV_PASSWORD="应用专用密码"
```

安全边界：凭据只发往 `CALDAV_BASE_URL` 配置的主机，其他地址一律拒绝；单响应 8MB 上限；建议用应用专用密码，不用主密码。

## 用法

CLI：

```bash
python shoushi.py calendars                          # 列出日历
python shoushi.py events <日历URL> 2026-12-14 2026-12-15
python shoushi.py create <日历URL> "牙医" 2026-12-15T09:00:00Z 2026-12-15T10:00:00Z
python shoushi.py create <日历URL> "全天" 2026-12-20 2026-12-21 --allday
python shoushi.py delete <日历URL> <uid>
python shoushi.py todos <日历URL> [--all]
python shoushi.py reference
```

MCP stdio：

```json
{"mcpServers": {"shoushi": {"command": "python3", "args": ["/路径/shoushi.py", "--mcp"],
  "env": {"CALDAV_BASE_URL": "...", "CALDAV_USERNAME": "...", "CALDAV_PASSWORD": "..."}}}}
```

六个工具：`shoushi_calendars` / `shoushi_events` / `shoushi_create` / `shoushi_delete` / `shoushi_todos` / `shoushi_reference`。

## 实测边界

- 支持 Nextcloud / Radicale / Fastmail / iCloud 等标准 CalDAV（Basic 认证）服务器；未逐一实测，红蓝自攻基于本地协议仿真。
- 循环事件按原序列整体读取/删除，不做单次展开（与上游对序列的整组操作口径一致）。
- 时区：带偏移的 ISO 时间在过滤时折算为 UTC；无时区时间按字面处理。

## 自测

```bash
python3 test_shoushi.py   # 17 项：解析/构造/主机闸门/假服务往返/MCP 往返
```

## 许可证

MIT。上游 caldav-mcp 为 MIT，本仓致谢其设计，代码为独立实现。

## Agent 一键接入

```bash
python shoushi.py calendars                          # 列出日历
```

- 自装手册：[docs/agent-setup.md](docs/agent-setup.md)
- 技能卡：[SKILL.md](SKILL.md)
