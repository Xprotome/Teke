# Teke FST 基础设施

本目录提供项目共用的 FST 方言解析器、转换器和报告写入约定。

## 版本与语法约定

- 写入版本统一为 **FST/1.1.2**；读取端继续接受 `FST/<数字版本>` 头。
- 注释支持 `//` 与历史 `#`。注释标记必须位于行首或前面有空白，且不在引号内；因此 `https://host/path`、`foo//bar` 不会被截断。
- `!var`、`pathbase`、Include、匿名映射 `_:`、`item:` 对象数组、标量列表、重复标量键与 fint 规则沿用解析器既有实现。
- JSON `null` 映射为 FST `null`。
- `fstc dump` 解析并规范化为 FST/1.1.2；`fstc json` 输出 JSON；`fstc from-json input.json output.fst` 将 JSON 对象写成 FST。

## 构建

在 Windows .NET Framework 4.8 开发环境（有 `csc`）或安装 Mono（有 `mcs`）的环境中：

```bash
bash lib/fst/build.sh
```

默认生成 `lib/fst/fstc.exe`。构建需要 `System.Web.Extensions.dll`（用于 JSON 反序列化）。

> `fstc.exe` 是构建产物，不在源码 patch 中伪造或放入空占位文件。当前生成环境没有 `csc`、`mcs`、Mono 或 .NET SDK，因此需要在目标 Windows/MSYS2 环境执行上述构建。

## `teke.report.v1`

所有命令级报告采用共同外层结构：

- `schema`: 固定 `teke.report.v1`
- `tool`: 稳定命令 ID，例如 `ir.build-txt`、`ma.compile`、`mod.delta`
- `status`: `success` / `failed` / `partial` / `cancelled`
- `started_at`、`finished_at`：带时区 ISO-8601 时间
- `duration_ms`、`exit_code`
- `input`、`output`、`summary`、`details`：按工具定义
- 重复 `item:`：事件或诊断，建议字段 `level`、`code`、`message`，并可附带模块、记录 ID 等上下文
- 空列表使用 `field: []`；对象数组除保留的 `item:` 事件数组外，序列化为具名块下的 `entry_000001` 等稳定键，避免 FST 的 `item:` 在同一作用域中合并不同数组

`report_schema.fst` 是字段形状示例；具体工具的 summary/details 字段允许扩展，但不得改变共同外层字段语义。报告与过程日志分离：报告记录一次执行的结构化结果，Console 日志记录执行过程和原始输出。JSON 仅作为兼容调试输出保留，不再作为本次工具报告的权威格式。

## Python 报告写入 API

```python
from pathlib import Path
from lib.fst.report import write_report

write_report(
    Path(output_dir) / "run_report.fst",
    "ir.build-txt",
    "success",
    duration_ms=12000,
    input={"source": "vendor/Native"},
    output={"directory": "build/ir/native"},
    summary={"modules_total": 27, "modules_success": 27},
)
```

若从工具目录运行，请将项目根目录加入 `sys.path`，然后 `from report import write_report`（将 `lib/fst` 加入路径）。

## Console 接口

- `tk fst check <file>`：语法检查
- `tk fst json <file> [--pretty]`：转换为 JSON
- `tk fst dump <file>`：规范化 FST
- `tk fst from-json <input.json> <output.fst>`：JSON 转 FST
- `tk report <report.fst>`：由 Console 解析并展示结构化报告
