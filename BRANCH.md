# MAIN 主线

## 目标
ABC IR 生成 + refname 静态表（跨来源验证最后拼图）

## 文件所有权
- teke/src/abc.py（新）
- teke/tools/build_abc.py（新）
- teke/catalogue/refname_table.txt（新）
- ir/schemas/v1/abc.schema.json（新）
- teke-console.py 的 tk abc / tk catalogue 子命令
- ir/tools/build_mspy_ir.py（ABC 接入点）
- teke/src/tirb/v02.py（保存 ABC 到 TIRB）

## 任务

### A. ABCIR schema（对照 NVsource 分析）
五类数据的**语义分类**（不能混为一谈）：

| 文件 | 性质 | 生成时机 | 规则 |
|---|---|---|---|
| variables | **稳定符号索引** | init+pre-scan+模块处理 | 保留顺序，追加新变量 |
| dialog_states | **稳定符号索引** | dialog 处理 | 15 固定 + 追加输出状态 |
| quick_strings | **稳定符号索引** | 模块处理期间 | 文本→ID，冲突延长，跨模块共享 |
| variable_uses | **派生统计** | 模块处理期间 | U(v)=1-D(v)+R(v) |
| tag_uses | **派生统计** | — | **原版禁用**（add_tag_use 是 pass） |

关键点：
- variables 前 100 个是 `reserved_01..reserved_100`，第一个非 reserved 是 `caravan_escort_state`（索引 100）
- variable_uses 的初始值是 1，不是 0
- tag_uses 有三种状态：disabled / enabled / unavailable（**不要**把原版空表解释为「所有资源未使用」）

### B. ABC 生成器
- 从 MSpy 源码提取 → `abc.tirb`（+ `json_compat/abc.ir.json`）
- `tk abc status` / `tk abc compare`
- 在 `tk ir build-mspy` 后自动生成

### C. refname 静态表
- `teke/catalogue/refname_table.txt`：`[native.factions]` 分段纯文本，每行一个符号
- `tk catalogue build-refnames` / `verify-refnames`
- `ir build-mspy` 接入回填（目前只有 `build-txt` 有）
- 验证 `compare-source-txt` 24/27 → 26/27

## 验收
- ABC 生成：27 模块 5 类数据齐全，与 NVsource 原版对照通过
- refname：compare-source-txt 24/27 → 26/27（strings 2 条真实差异保留）
- `tk test` 通过

## 依赖
- ARCH 的目录重构（先和 ARCH 协商路径，重构前可用相对路径）
