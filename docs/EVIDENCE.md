# EVIDENCE · 声称即对账

## 声称即对账表

| 产品声称 | 证据类型 | 如何复现 | 预期结果 |
| --- | --- | --- | --- |
| 单文件 CalDAV 日历闸：让智能体读写你自己的日历服务器。纯 Python 标准库，零依赖，CLI 与 MCP stdio 双形态。 | README 审读 | 阅读 README.md 开头定位节 | 定位与仓库内容一致 |
| 可经 `python` 运行 | 命令实测 | `python shoushi.py calendars                          # 列出日历` | 命令可跑通，输出与 README 一致 |

## 证据待补

本仓为存量仓，产品能力的逐项对账表待补；当前以 README 为权威说明，未在此编造数值。

## 一键复现

```bash
python shoushi.py calendars                          # 列出日历
python3 test_shoushi.py   # 17 项：解析/构造/主机闸门/假服务往返/MCP 往返
```

## 回链

维护者站点与成果总册：[huodouai.com](https://huodouai.com)
