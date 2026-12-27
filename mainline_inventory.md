# Teke 主线文件清点

- 总文件数：**185**
- 总行数：**44,998**
- 未跟踪：7，已修改：0

## 按层统计

| 层 | 文件数 |
|---|---:|
| `console` — Console / 启动 | ['teke-console.sh'] |
| `config` — Config / 路径 | ['teke-console.log.fst', 'teke.config.fst', 'teke/src/config.py'] |
| `fst_c` — FST C parser | ['lib/fst/.gitignore', 'lib/fst/README.md', 'lib/fst/REPLACE_GUIDE.md', 'lib/fst/build.sh', 'lib/fst/fst_api.py', 'lib/fst/fst_cli.py', 'lib/fst/include/fst.h', 'lib/fst/native/.gitkeep', 'lib/fst/native/linux-x64/abi-smoke', 'lib/fst/native/linux-x64/fstc', 'lib/fst/native/linux-x64/libfstc.so', 'lib/fst/native/win-x64/fstc.dll', 'lib/fst/native/win-x64/fstc.exe', 'lib/fst/native/win-x64/libfstc.dll.a', 'lib/fst/report.py', 'lib/fst/report_cli.py', 'lib/fst/src/fst.c', 'lib/fst/tests/abi_smoke.c', 'lib/fst/tests/console-log.fst', 'lib/fst/tests/from-json.fst', 'lib/fst/tests/include/defaults.fst', 'lib/fst/tests/include/main.fst', 'lib/fst/tests/roundtrip.fst', 'lib/fst/tests/sample.fst', 'lib/fst/tests/sample.json', 'lib/fst/tests/test_fst.py', 'lib/fst/tests/test_python_api.py'] |
| `ir_core` — Canonical IR 核心 | ['ir/src/ir_v1/canonical_ir.py', 'ir/src/ir_v1/ir_to_txt.py', 'ir/src/ir_v1/ir_v1_to_native_txt.py', 'ir/src/ir_v1/ms_ir_to_native_txt.py', 'ir/src/ir_v1/ms_to_ir.py', 'ir/src/ir_v1/ms_to_ir_v1.py', 'ir/src/ir_v1/native_txt_parsers.py', 'ir/src/ir_v1/operands.py', 'ir/src/ir_v1/txt_to_ir.py', 'ir/src/ir_v1/txt_to_ir_v1.py'] |
| `ir_tools` — IR 工具 | ['ir/tools/build_ir_tirb.py', 'ir/tools/build_ms_tirb_v02.py', 'ir/tools/build_mspy_ir.py', 'ir/tools/build_native_target_context.py', 'ir/tools/build_operation_profile.py', 'ir/tools/build_txt_to_ir_v1_all.py', 'ir/tools/capture_ms_sources_py3_compat.py', 'ir/tools/compile_and_verify_ir_to_txt.py', 'ir/tools/compile_and_verify_ms_ir_to_txt.py', 'ir/tools/verify_items_ir_teke.py', 'ir/tools/verify_items_native_ms_txt.py', 'ir/tools/verify_teke_ir_bridge.py'] |
| `ir_schema` — IR Schema | ['ir/schemas/v1/animations.schema.json', 'ir/schemas/v1/dialogs.schema.json', 'ir/schemas/v1/factions.schema.json', 'ir/schemas/v1/game_menus.schema.json', 'ir/schemas/v1/info_pages.schema.json', 'ir/schemas/v1/ir_schema.fst', 'ir/schemas/v1/items.schema.json', 'ir/schemas/v1/map_icons.schema.json', 'ir/schemas/v1/meshes.schema.json', 'ir/schemas/v1/mission_templates.schema.json', 'ir/schemas/v1/module_registry.json', 'ir/schemas/v1/particle_systems.schema.json', 'ir/schemas/v1/parties.schema.json', 'ir/schemas/v1/party_templates.schema.json', 'ir/schemas/v1/postfx_params.schema.json', 'ir/schemas/v1/presentations.schema.json', 'ir/schemas/v1/quests.schema.json', 'ir/schemas/v1/scene_props.schema.json', 'ir/schemas/v1/scenes.schema.json', 'ir/schemas/v1/scripts.schema.json', 'ir/schemas/v1/simple_triggers.schema.json', 'ir/schemas/v1/skills.schema.json', 'ir/schemas/v1/skins.schema.json', 'ir/schemas/v1/sounds.schema.json', 'ir/schemas/v1/strings.schema.json', 'ir/schemas/v1/tableaus.schema.json', 'ir/schemas/v1/tracks.schema.json', 'ir/schemas/v1/triggers.schema.json', 'ir/schemas/v1/troops.schema.json'] |
| `tirb` — TIRB 存储 | ['teke/src/tirb/__init__.py', 'teke/src/tirb/build_c11.sh', 'teke/src/tirb/build_c11_msys2.sh', 'teke/src/tirb/io.py', 'teke/src/tirb/roundtrip_memory.c', 'teke/src/tirb/test_writer.c', 'teke/src/tirb/test_writer_ops.c', 'teke/src/tirb/tirb02_reader.c', 'teke/src/tirb/tirb02_reader_api.c', 'teke/src/tirb/tirb02_writer.c', 'teke/src/tirb/tirb02_writer.h', 'teke/src/tirb/v02.py'] |
| `ma` — MA 布局 / 重建 | ['teke/src/ma/__init__.py', 'teke/src/ma/builder.py', 'teke/src/ma/layout.py'] |
| `teke_lang` — Teke 语言层 | ['teke/src/lang/__init__.py', 'teke/src/lang/parse.py', 'teke/src/lang/runtime.py', 'teke/src/lang/tokens.py'] |
| `teke_surface` — Surface 层 | ['teke/src/surface/__init__.py', 'teke/src/surface/lower.py', 'teke/src/surface/operator_map.py', 'teke/src/surface/registry.py', 'teke/src/surface/sugar.py'] |
| `teke_module_ir` — Teke 模块 surface | ['teke/src/module_ir/__init__.py', 'teke/src/module_ir/block_codec.py', 'teke/src/module_ir/conformance.py', 'teke/src/module_ir/constants.py', 'teke/src/module_ir/factions.py', 'teke/src/module_ir/generic.py', 'teke/src/module_ir/info_pages.py', 'teke/src/module_ir/items.py', 'teke/src/module_ir/items_profile.py', 'teke/src/module_ir/operands.py', 'teke/src/module_ir/operations.py', 'teke/src/module_ir/parties.py', 'teke/src/module_ir/party_common.py', 'teke/src/module_ir/party_templates.py', 'teke/src/module_ir/quests.py', 'teke/src/module_ir/sounds.py', 'teke/src/module_ir/strings.py', 'teke/src/module_ir/symbols.py', 'teke/src/module_ir/triggers.py', 'teke/src/module_ir/troops.py'] |
| `teke_translate` — Teke ↔ IR 翻译 | ['teke/src/translate/__init__.py', 'teke/src/translate/ir_to_teke.py', 'teke/src/translate/profiles.py', 'teke/src/translate/teke_to_ir.py'] |
| `teke_bridge` — IR bridge / CLI / zstd | ['teke/src/cli.py', 'teke/src/ir_bridge.py', 'teke/src/zstd.py'] |
| `teke_closure` — Closure 依赖图 | ['teke/src/closure/__init__.py', 'teke/src/closure/graph.py', 'teke/src/closure/query.py'] |
| `teke_delta` — Delta Mod | ['teke/src/delta/__init__.py', 'teke/src/delta/apply.py', 'teke/src/delta/diff.py', 'teke/src/delta/plan.py'] |
| `teke_modpatch` — Operation Patch | ['teke/src/modpatch/__init__.py', 'teke/src/modpatch/operations.py'] |
| `teke_ms` — Module System 转换 | ['teke/src/ms/__init__.py', 'teke/src/ms/convert/__init__.py', 'teke/src/ms/convert/native.py', 'teke/src/ms/convert/operator_map.runtime.json', 'teke/src/ms/core.py', 'teke/src/ms/work/__init__.py', 'teke/src/ms/work/native_flag_tables.py'] |
| `teke_tools` — Teke 高级工具 | ['teke/tools/apply_split_plan.py', 'teke/tools/audit_surfaces.py', 'teke/tools/benchmark_micro.py', 'teke/tools/build_ma_tree.py', 'teke/tools/build_mods.py', 'teke/tools/build_operand_names.py', 'teke/tools/build_surface_registry.py', 'teke/tools/compare_ir_dirs.py', 'teke/tools/compare_source_txt_ir.py', 'teke/tools/create_frontier_chronicles_mod.py', 'teke/tools/ir_to_teke.py', 'teke/tools/ma_compile.py', 'teke/tools/mod_order.py', 'teke/tools/modcompact.py', 'teke/tools/modmap_build.bat', 'teke/tools/modmap_build.py', 'teke/tools/modmap_build.sh', 'teke/tools/module_surface.py', 'teke/tools/probe_confirmed_coverage.py', 'teke/tools/profile_teke_parse.py', 'teke/tools/rebuild_ma_from_fst_ir.py', 'teke/tools/reformat_ma_tree.py', 'teke/tools/run_sugar_tests.py', 'teke/tools/teke_to_ir.py', 'teke/tools/tirb_workflow.py', 'teke/tools/verify_frontier_chronicles_mod.py', 'teke/tools/verify_tirb_teke_roundtrip.py'] |
| `catalogue` — Catalogue 资源 | ['teke/catalogue/Teke_Operation_Syntax.xlsx', 'teke/catalogue/operand_names.json', 'teke/catalogue/operation_profile_v0.4.json.gz', 'teke/catalogue/operations.json.gz', 'teke/catalogue/operator_map.csv', 'teke/catalogue/teke_surface_registry.json'] |
| `layout` — MA 路由布局 | ['teke/layouts/module_architecture - 副本.txt', 'teke/layouts/module_architecture.fst'] |
| `external` — 外部依赖 (bin) | ['lib/libzstd.dll'] |


## Console / 启动 (`console`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `teke-console.sh` | 30 | tracked |  |  |

## Config / 路径 (`config`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `teke-console.log.fst` | 881 | tracked |  |  |
| `teke.config.fst` | 13 | tracked |  |  |
| `config.py` | 263 | tracked | Teke 项目配置读取与写入。 | `_flatten(data, prefix)`, `_load_fst(root, path)`, `load_config(root)` |

## FST C parser (`fst_c`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `.gitignore` | 0 | tracked |  |  |
| `README.md` | 0 | tracked |  |  |
| `REPLACE_GUIDE.md` | 0 | tracked |  |  |
| `build.sh` | 47 | tracked |  |  |
| `fst_api.py` | 69 | tracked | Python ctypes binding for the GCC-built FST C library. | `_library_path()`, `_load()`, `_read(pointer)` |
| `fst_cli.py` | 36 | tracked | Command-line frontend for the FST C library. | `main()` |
| `fst.h` | 52 | tracked |  |  |
| `.gitkeep` | 0 | tracked |  |  |
| `abi-smoke` | 0 | untracked |  |  |
| `fstc` | 0 | untracked |  |  |
| `libfstc.so` | 0 | untracked |  |  |
| `fstc.dll` | 0 | untracked |  |  |
| `fstc.exe` | 0 | untracked |  |  |
| `libfstc.dll.a` | 0 | untracked |  |  |
| `report.py` | 126 | tracked | Shared Teke FST/1.1.2 report writer (report schema teke.report.v1). | `_key(value)`, `_scalar(value)`, `_write_mapping(data, depth, out)` |
| `report_cli.py` | 30 | tracked | Convert a legacy JSON report or captured command log into teke.report.v1. | `main()` |
| `fst.c` | 2372 | tracked |  | `seterr`, `bneed`, `bputn` |
| `abi_smoke.c` | 22 | tracked |  | `main` |
| `console-log.fst` | 16 | tracked |  |  |
| `from-json.fst` | 12 | tracked |  |  |
| `defaults.fst` | 7 | tracked |  |  |
| `main.fst` | 10 | tracked |  |  |
| `roundtrip.fst` | 25 | tracked |  |  |
| `sample.fst` | 26 | tracked |  |  |
| `sample.json` | 0 | tracked |  |  |
| `test_fst.py` | 90 | tracked |  | `_utf8_run()`, `run()` |
| `test_python_api.py` | 31 | tracked |  | `_utf8_run()` |

## Canonical IR 核心 (`ir_core`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `canonical_ir.py` | 61 | tracked | Canonical IR v1 model/constants. | `registry()`, `module_ids()`, `module_entries()` |
| `ir_to_txt.py` | 1147 | tracked | Canonical IR v1 -> Native TXT semantic compiler. | `_schema_validator(module_id)`, `_encode_lines(lines)`, `_counted_document(module_id, rows)` |
| `ir_v1_to_native_txt.py` | 3 | tracked |  |  |
| `ms_ir_to_native_txt.py` | 640 | tracked | MS-origin Canonical IR -> Native TXT semantic input adapter. | `_record_name(record)`, `_iter_operation_blocks(module_id, document)`, `_encoded(s)` |
| `ms_to_ir.py` | 244 | tracked | MS Python-module capture -> Canonical IR v1. | `load_opcode_profile()`, `opcode_name(raw_code)`, `decode(v)` |
| `ms_to_ir_v1.py` | 3 | tracked |  |  |
| `native_txt_parsers.py` | 1019 | tracked | Strict parsers for Native TXT formats whose record framing is established | `_read(path)`, `_header_count(lines, label)`, `_identity(module_id, name, index)` |
| `operands.py` | 314 | tracked | Packed operation operands: decode to readable Teke symbols and back. | `_mask(bits)` |
| `txt_to_ir.py` | 159 | tracked | Strict, fail-closed Native TXT -> Canonical IR v1 entry point. | `_load_registry()`, `_schema_validator(module_id)`, `_detect_encoding(raw)` |
| `txt_to_ir_v1.py` | 3 | tracked |  |  |

## IR 工具 (`ir_tools`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `build_ir_tirb.py` | 61 | tracked | Build TIRB 0.2 storage snapshots for existing Canonical IR JSON directories. | `convert_dir(source, target)`, `main()` |
| `build_ms_tirb_v02.py` | 33 | tracked | Build TIRB 0.2 storage files from MSpy/MS-origin Canonical IR v1 documents. | `main(argv)` |
| `build_mspy_ir.py` | 244 | tracked | Build MS-origin Canonical IR from an NVsource-style Python Module System tree. | `sha256(path)`, `make_compat_copy(source, destination)`, `main()` |
| `build_native_target_context.py` | 26 | tracked | Freeze the Native global-variable slot table from the supplied Native TXT set. | `main()` |
| `build_operation_profile.py` | 123 | tracked | Build the compact opcode binding profile from the maintained operation catalogue. | `sha(path)`, `header_values(path)`, `build(catalogue_path, header_path, syntax_path, output)` |
| `build_txt_to_ir_v1_all.py` | 34 | tracked | Rebuild all 27 Canonical IR v1 modules from Native TXT inputs. | `main()` |
| `capture_ms_sources_py3_compat.py` | 116 | tracked | Rebuild typed MS source captures from an isolated Python-3-compatible NVsource copy. | `encode(value, counts)`, `sha256(path)`, `main()` |
| `compile_and_verify_ir_to_txt.py` | 71 | tracked | Compile 27 IR v1 documents and compare output with the Native TXT baseline. | `main()` |
| `compile_and_verify_ms_ir_to_txt.py` | 189 | tracked | Compile all MS-origin IR modules and compare outputs with Native TXT references. | `sha256(data)`, `_txt_operation_blocks(module_id, document)`, `_raw_opcode(operation)` |
| `verify_items_ir_teke.py` | 80 | tracked | Verify Items IR <-> Teke semantic roundtrips for TXT- and MS-origin data. | `semantic_projection(document)`, `verify(source_path, label, schema_dir, out_dir)`, `main()` |
| `verify_items_native_ms_txt.py` | 204 | tracked | Rebuild and verify the Native Items MS/TXT -> IR acceptance slice. | `_load_json(path)`, `_resource_name_document(module_id)`, `_txt_operation_names_to_codes(document, name_to_code)` |
| `verify_teke_ir_bridge.py` | 65 | tracked | Full-module semantic roundtrip acceptance for Canonical IR <-> Teke. | `walk(value)`, `main()` |

## IR Schema (`ir_schema`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `animations.schema.json` | 0 | tracked |  |  |
| `dialogs.schema.json` | 0 | tracked |  |  |
| `factions.schema.json` | 0 | tracked |  |  |
| `game_menus.schema.json` | 0 | tracked |  |  |
| `info_pages.schema.json` | 0 | tracked |  |  |
| `ir_schema.fst` | 2021 | tracked |  |  |
| `items.schema.json` | 0 | tracked |  |  |
| `map_icons.schema.json` | 0 | tracked |  |  |
| `meshes.schema.json` | 0 | tracked |  |  |
| `mission_templates.schema.json` | 0 | tracked |  |  |
| `module_registry.json` | 0 | tracked |  |  |
| `particle_systems.schema.json` | 0 | tracked |  |  |
| `parties.schema.json` | 0 | tracked |  |  |
| `party_templates.schema.json` | 0 | tracked |  |  |
| `postfx_params.schema.json` | 0 | tracked |  |  |
| `presentations.schema.json` | 0 | tracked |  |  |
| `quests.schema.json` | 0 | tracked |  |  |
| `scene_props.schema.json` | 0 | tracked |  |  |
| `scenes.schema.json` | 0 | tracked |  |  |
| `scripts.schema.json` | 0 | tracked |  |  |
| `simple_triggers.schema.json` | 0 | tracked |  |  |
| `skills.schema.json` | 0 | tracked |  |  |
| `skins.schema.json` | 0 | tracked |  |  |
| `sounds.schema.json` | 0 | tracked |  |  |
| `strings.schema.json` | 0 | tracked |  |  |
| `tableaus.schema.json` | 0 | tracked |  |  |
| `tracks.schema.json` | 0 | tracked |  |  |
| `triggers.schema.json` | 0 | tracked |  |  |
| `troops.schema.json` | 0 | tracked |  |  |

## TIRB 存储 (`tirb`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 1 | tracked |  |  |
| `build_c11.sh` | 10 | tracked |  |  |
| `build_c11_msys2.sh` | 11 | tracked |  |  |
| `io.py` | 145 | tracked | TIRB 0.2 storage adapter for Teke / Canonical IR v1. | `_project_root(root)`, `_catalogue(root, syntax_path)`, `load_document(path)` |
| `roundtrip_memory.c` | 4 | tracked |  | `main` |
| `test_writer.c` | 9 | tracked |  | `str`, `map`, `main` |
| `test_writer_ops.c` | 10 | tracked |  | `str`, `num`, `map` |
| `tirb02_reader.c` | 47 | tracked |  | `rd16`, `rd32`, `rd64` |
| `tirb02_reader_api.c` | 44 | tracked |  | `r16`, `errset`, `valid_utf8` |
| `tirb02_writer.c` | 33 | tracked |  | `reserve`, `put`, `byte` |
| `tirb02_writer.h` | 26 | tracked |  |  |
| `v02.py` | 604 | tracked | TIRB 0.2 experimental Canonical IR v1 encoder/decoder. | `uvar(n)`, `read_uvar(b, pos)`, `vint(n)` |

## MA 布局 / 重建 (`ma`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 0 | tracked |  |  |
| `builder.py` | 56 | tracked | MA builder orchestration. | `build_reference(ir_dir, out_dir)`, `apply_split_plan(source, proposed, out)`, `compile_tree(ma_dir, out_dir)` |
| `layout.py` | 184 | tracked | MA architecture FST (format 3). | `_fail(line, message)`, `_indent(raw)`, `_record(path, identifier, occurrence)` |

## Teke 语言层 (`teke_lang`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 5 | tracked | Teke language core. |  |
| `parse.py` | 564 | tracked | Teke parser. | `parse(source)` |
| `runtime.py` | 426 | tracked | Semantics and interpreter. | `validate(program)`, `_where(node)`, `_refuse(node, detail)` |
| `tokens.py` | 241 | tracked | Lexer and AST nodes. | `_decode_string(raw, prefix)`, `_strip_multiline_comments(source)`, `tokenize(text, line)` |

## Surface 层 (`teke_surface`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 2 | tracked | Surface sugar layer. |  |
| `lower.py` | 730 | tracked | Lower surface AST to native-style op lists (MS tuples). | `_looks_float(node)`, `_either_float(a, b)`, `_atom_name(n)` |
| `operator_map.py` | 803 | tracked | Single loader/converter/recognition layer for ``operator_map.csv``. | `_s(value)`, `load_rows(path)`, `load_table(path)` |
| `registry.py` | 165 | tracked | Confirmed surface forms loaded from catalogue/teke_surface_registry.json. | `_paths()`, `load_registry(force)`, `by_source(name)` |
| `sugar.py` | 61 | tracked | Frozen surface-syntax helpers (Teke_Operation_Mapping_Frozen). |  |

## Teke 模块 surface (`teke_module_ir`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 14 | tracked | Module-specific IR <-> Teke semantic adapters. |  |
| `block_codec.py` | 532 | tracked | Teke control-flow blocks <-> flat IR operations. | `_opcode(operation)`, `_is_condition(operation, table)`, `_texts(operation, codec)` |
| `conformance.py` | 1410 | tracked | Per-module conformance rules for the schema-driven generic surface. | `_domain(key)`, `decode_flags(prefix, value)`, `encode_flags(prefix, value)` |
| `constants.py` | 201 | tracked | Native constant registry (the "constants" dependency). | `_project_root()`, `native_source_dir()`, `_eval(node, env)` |
| `factions.py` | 327 | tracked | Factions canonical Teke surface (Draft 0.3 §3.1.3). | `_fail(line, message)`, `_quote(value)`, `_format_number(value)` |
| `generic.py` | 743 | tracked | Schema-driven generic module surface (coverage tier). | `_is_operation_list(value)`, `_is_ref(value)`, `_is_scalar(value)` |
| `info_pages.py` | 163 | tracked | Info pages canonical Teke surface (Draft 0.3 §3.3). | `_fail(line, message)`, `_quote(value)`, `emit_document(document)` |
| `items.py` | 702 | tracked | Items canonical Teke surface (Draft 0.3 §3.1 / §5). | `_fail(line, message)`, `_number(value)`, `_quote(value)` |
| `items_profile.py` | 186 | tracked | Items semantic Profile v0.1. | `_fail(path, message)`, `_number(value, path)`, `_string(value, path)` |
| `operands.py` | 2 | tracked |  |  |
| `operations.py` | 166 | tracked | Shared operation statement emission/parsing for module profiles. | `_sugar_table()`, `_native_head(token)`, `emit_operation(operation, codec)` |
| `parties.py` | 290 | tracked | Parties canonical Teke surface (Draft 0.3 §3.1.4). | `_fail(line, message)`, `_quote(value)`, `emit_document(document)` |
| `party_common.py` | 135 | tracked | Shared party/party-template helpers: flags, enums and build-index references. | `decode_flags(value, codec)`, `encode_flags(tokens, codec)`, `decode_personality(value)` |
| `party_templates.py` | 286 | tracked | Party templates canonical Teke surface (Draft 0.3 §3.1.5). | `_fail(line, message)`, `_quote(value)`, `emit_document(document)` |
| `quests.py` | 208 | tracked | Quests canonical Teke surface (Draft 0.3 §3.1). | `_fail(line, message)`, `_quote(value)`, `encode_flags(value)` |
| `sounds.py` | 301 | tracked | Sounds canonical Teke surface. | `_fail(line, message)`, `_sample_lines(samples)`, `_parse_sample(body, line)` |
| `strings.py` | 211 | tracked | Strings canonical Teke surface (Draft 0.3 §3.3.19, implicit-field form). | `_fail(line, message)`, `_quote(value)`, `_text_of(record)` |
| `symbols.py` | 291 | tracked | Canonical Teke symbol domains for integer flag fields. | `_table(prefix)`, `_pairs(prefix)`, `_dedupe_by_value(pairs)` |
| `triggers.py` | 378 | tracked | Global triggers canonical Teke surface (Draft 0.3 §3.2). | `_fail(line, message)`, `_interval_names()`, `_format_number(value)` |
| `troops.py` | 777 | tracked | Troops canonical Teke surface (Draft 0.3 §3.1.2). | `_face_constants()`, `_face_value(words)`, `_face_words(value)` |

## Teke ↔ IR 翻译 (`teke_translate`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 0 | tracked |  |  |
| `ir_to_teke.py` | 24 | tracked | 5. Canonical IR -> Teke surface (public translator entry). | `load_ir(module, ir_dir)`, `emit_teke(module, document)`, `emit_document(module, document)` |
| `profiles.py` | 111 | tracked | Internal module-profile registry shared by the two Teke translators. | `_profile_accepts_codec(profile)`, `load_ir(module, ir_dir)`, `factions(module, ir_dir)` |
| `teke_to_ir.py` | 32 | tracked | 4. Teke surface -> Canonical IR (public translator entry). | `parse_teke(module, text)`, `parse_document(module, text)` |

## IR bridge / CLI / zstd (`teke_bridge`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `cli.py` | 244 | tracked | Teke orchestration CLI (public entry points). | `_ensure_paths()`, `cmd_txt_to_ir(args)`, `cmd_ms_to_ir(args)` |
| `ir_bridge.py` | 515 | tracked | Canonical IR v1 <-> structural Teke bridge. | `_quote(value)`, `_operation_source_aliases()`, `_split_modifiers(opcode)` |
| `zstd.py` | 121 | tracked | ctypes 封装 lib/libzstd.dll。一次性接口（compress/decompress/info）。 | `_find_dll(root)`, `_setup(lib)`, `load(root)` |

## Closure 依赖图 (`teke_closure`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 0 | tracked |  |  |
| `graph.py` | 181 | tracked | IR/FST reference graph. | `node_key(module, name)`, `iter_references(value)`, `iter_operation_references(value)` |
| `query.py` | 59 | tracked | Closure graph queries. | `_key(graph, key)`, `_adjacency(graph)`, `references(graph, key)` |

## Delta Mod (`teke_delta`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 0 | tracked |  |  |
| `apply.py` | 78 | tracked | Apply an IR delta plan to a source IR directory. | `_load(path)`, `apply_plan(plan, source_dir, out_dir)` |
| `diff.py` | 96 | tracked | Semantic diff for Canonical IR directories. | `_load_dir(path)`, `_record_name(record, index)`, `_record_key(record, index, seen)` |
| `plan.py` | 24 | tracked | Build and serialize a delta plan. | `build_plan(diff)`, `write_plan(plan, path)` |

## Operation Patch (`teke_modpatch`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 13 | tracked | Structured patches for Canonical IR operation sequences. |  |
| `operations.py` | 706 | tracked | Structural matching for Warband Canonical IR operation sequences. | `_opcode(op)`, `build_structure(operations)`, `flatten_structure(root)` |

## Module System 转换 (`teke_ms`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `__init__.py` | 2 | tracked | Module System pipeline. |  |
| `__init__.py` | 6 | tracked | MS helper package. |  |
| `native.py` | 921 | tracked | Native MS (module_*.py) structural loader based on Python AST. | `_stdlib_module(name)`, `_max_player_rating(rating)`, `_read_source(path)` |
| `operator_map.runtime.json` | 0 | tracked |  |  |
| `core.py` | 276 | tracked | IR + operator catalog. | `_op_n_map()`, `_resolve_op_n(name)`, `normalize_txt_op(op)` |
| `__init__.py` | 6 | tracked | MS helper package. |  |
| `native_flag_tables.py` | 3 | tracked |  |  |

## Teke 高级工具 (`teke_tools`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `apply_split_plan.py` | 165 | tracked | Apply an FST v3 split plan to a canonical MA tree. | `_source_blocks(tree, document, module)`, `apply(source, proposed, out, check)`, `main(argv)` |
| `audit_surfaces.py` | 226 | tracked | Audit all module Teke surfaces and report quality metrics. | `_is_op_list(value)`, `_count_ops(value)`, `_count_locals(value)` |
| `benchmark_micro.py` | 148 | tracked | Repeatable local microbenchmarks for MA layout and TIRB codec paths. | `measure(fn, warmup, runs)`, `run(warmup, runs)`, `main(argv)` |
| `build_ma_tree.py` | 205 | tracked | Build the canonical Teke MA tree + ``module_architecture.fst``. | `rewrite_path(path)`, `split_blocks(text, module)`, `read_record_order(zip_path)` |
| `build_mods.py` | 369 | tracked | Build test tekemods from IR diffs, closures, and source TXT. | `_write_json(path, data)`, `_module_profile(module)`, `_make_codec(codec_dir, global_variables)` |
| `build_operand_names.py` | 398 | tracked | Build ``teke/catalogue/operand_names.json`` from the Native sources. | `_op_name(node)`, `_is_block(node)`, `_opcode_tables(header_operations)` |
| `build_surface_registry.py` | 507 | tracked | Build teke/catalogue/teke_surface_registry.json from operator_map.csv (legacy xlsx fallback). | `_s(x)`, `_pick_canonical_expr(expr)`, `_tokens_from_rest(rest)` |
| `compare_ir_dirs.py` | 46 | tracked | Compare Canonical IR directories by module, record identity and semantic payload. | `load_dir(path)`, `key(record, index)`, `main()` |
| `compare_source_txt_ir.py` | 83 | tracked | Verify NVsource-origin IR and Native-TXT-origin IR through one TXT normalization path. | `identity(record)`, `compare(left, right)`, `main()` |
| `create_frontier_chronicles_mod.py` | 184 | tracked | Create a multi-module independent Teke Mod Pack and integrate it into MA FST v3. | `load_doc(module)`, `rec_name(module, r)`, `find(module, name)` |
| `ir_to_teke.py` | 36 | tracked | Emit Canonical IR v1 module documents as structural Teke files. | `main()` |
| `ma_compile.py` | 409 | tracked | Compile a MA tree of canonical Teke files into Native TXT. | `record_key(module, record_name)`, `record_name_for(module, key)`, `_record_name(module, record)` |
| `mod_order.py` | 89 | tracked | Inspect and validate the explicit tekemod application order. | `_load_manifest(mod_dir)`, `load_mods(mods_dir)`, `load_order(mods_dir, order_path)` |
| `modcompact.py` | 686 | tracked | Compose selected tekemods into a new IR context and compile Native TXT. | `_record_name(record)`, `_set_build_index(record, index)`, `_load_ir_dir(path)` |
| `modmap_build.bat` | 7 | tracked |  |  |
| `modmap_build.py` | 329 | tracked | Build and validate Mod contribution maps, then compose item modifications. | `_strip_comment(s)`, `parse_manifest(path)`, `_literal(s)` |
| `modmap_build.sh` | 6 | tracked |  |  |
| `module_surface.py` | 238 | tracked | Emit / parse / check module-specific canonical Teke surfaces. | `_load_ir(module, ir_dir)`, `_factions(module, ir_dir)`, `_emit(module, document, ir_dir)` |
| `probe_confirmed_coverage.py` | 276 | tracked | Probe confirmed_syntax: lower + arity vs catalog param counts. | `_args_from_params(row, skip_first)`, `synth(row)`, `expected_arity(row)` |
| `profile_teke_parse.py` | 70 | tracked | Function-level timing for Teke -> IR; writes a JSON timing report. | `instrument(owner, name, label)` |
| `rebuild_ma_from_fst_ir.py` | 75 | tracked | Rebuild a routed MA tree from Canonical TXT-origin IR and an existing FST v3. | `split_blocks(text, module)`, `main()` |
| `reformat_ma_tree.py` | 177 | tracked | Reformat an existing MA tree through the canonical IR emitters. | `_face_context(fst_document, ma_dir)`, `build_from_ir(ma_dir, out_dir, ir_dir)`, `reformat(ma_dir, out_dir)` |
| `run_sugar_tests.py` | 46 | tracked | Parse + lower teke sugar samples; print native op lists. | `main()` |
| `teke_to_ir.py` | 33 | tracked | Import structural Teke module documents into Canonical IR v1. | `main()` |
| `tirb_workflow.py` | 97 | tracked | Console-owned Canonical IR <-> TIRB and Teke round-trip workflows. | `documents_in(directory)`, `build(args)`, `roundtrip(args)` |
| `verify_frontier_chronicles_mod.py` | 67 | tracked |  |  |
| `verify_tirb_teke_roundtrip.py` | 34 | tracked | Verify TIRB 0.2 -> Teke -> Canonical IR v1 -> TIRB 0.2 semantic roundtrip. | `main()` |

## Catalogue 资源 (`catalogue`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `Teke_Operation_Syntax.xlsx` | 0 | tracked |  |  |
| `operand_names.json` | 0 | tracked |  |  |
| `operation_profile_v0.4.json.gz` | 0 | tracked |  |  |
| `operations.json.gz` | 0 | tracked |  |  |
| `operator_map.csv` | 0 | tracked |  |  |
| `teke_surface_registry.json` | 0 | tracked |  |  |

## MA 路由布局 (`layout`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `module_architecture - 副本.txt` | 0 | untracked |  |  |
| `module_architecture.fst` | 14052 | tracked |  |  |

## 外部依赖 (bin) (`external`)

| 文件 | 行数 | git | 职责 | 关键接口 |
|---|---:|---|---|---|
| `libzstd.dll` | 0 | tracked |  |  |
