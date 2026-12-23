# Agent 自装手册 — shoushi

## 1. 环境确认

```bash
python3 --version
```

## 2. 安装

```bash
git clone https://github.com/tanbopiao/shoushi.git
cd shoushi
# 安装与运行方式见 README 快速开始节
```

## 3. 验证

```bash
python3 test_shoushi.py   # 17 项：解析/构造/主机闸门/假服务往返/MCP 往返
```

## 4. 首次调用自检

按 README 快速开始/用法节跑一遍，输出与 README 预期一致即接入完成。

## 5. 常见问题

- **安装失败**：确认网络可达与 Python 版本；具体依赖以 README 为准。
- **行为与 README 不符**：以 README 最新说明为准，必要时提 issue。
