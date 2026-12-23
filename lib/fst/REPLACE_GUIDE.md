# FST C/GCC 替换说明

本包只替换 FST 引擎及其 Python 适配层，不是整个 `lib/fst` 目录的无条件删除包。

## 覆盖/合并到项目

将包内 `lib/fst/` 下的文件合并到项目同名目录：

- 覆盖 `include/fst.h`
- 覆盖 `src/fst.c`（新增）
- 覆盖 `build.sh`
- 覆盖 `fst_api.py`
- 覆盖 `fst_cli.py`
- 覆盖 `README.md`
- 合并 `tests/` 中新增的测试文件和 fixtures

**保留**项目现有的 `report.py`、`report_schema.fst`、报告相关测试以及其他与报告写入有关的 Python 文件。本包不替换这些报告基础设施。

## 删除旧 C# 实现

确认新文件复制完成后，删除旧 C# 专用文件（存在时）：

- `Program.cs`
- `FstNativeApi.cs`
- `Fstc.Native.csproj`
- `build.bat`
- 旧版 `fstc.exe`（如果位于 `lib/fst/` 根目录）

`native/win-x64/fstc.dll` 和 `native/linux-x64/libfstc.so` 是构建产物，运行新 `build.sh` 时会由 GCC 重建；不要把旧 DLL/SO 当成新实现继续使用。

## 首次构建（必须在 Git Bash / MSYS2 UCRT64 内）

```bash
cd /d/GAMEDEV/MBW-source
bash lib/fst/build.sh
```

不要执行旧版 `build.bat`。当前旧 Console 的 `tk fst build` 路由可能仍会调用 `build.bat` / `cmd.exe`；在 Console 路由改为直接执行 `bash "$ROOT/lib/fst/build.sh"` 之前，首次构建请使用上面的 Bash 命令。

构建成功后，Windows 侧应生成：

- `lib/fst/native/win-x64/fstc.dll`
- `lib/fst/native/win-x64/fstc.exe`

然后可在 Git Bash 中执行：

```bash
python lib/fst/fst_cli.py check lib/fst/tests/sample.fst
python lib/fst/fst_cli.py json lib/fst/tests/sample.fst --pretty
```

## 安全建议

先备份当前 `lib/fst/`，复制后检查 `git status --short` 和 `git diff`。不要删除 `report.py` / `report_schema.fst`，也不要覆盖项目其他目录。
