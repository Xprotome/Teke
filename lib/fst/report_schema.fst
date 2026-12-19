FST/1.1.2

// teke.report.v1 — 所有 tk 工具运行报告的共同外层结构。
// input/output/summary/details 的内部字段由具体工具定义。
report:
    schema=teke.report.v1
    tool=ir.build-txt
    status=success // success | failed | partial | cancelled
    started_at=2026-12-19T10:00:00+08:00
    finished_at=2026-12-19T10:00:12+08:00
    duration_ms=12000
    exit_code=0

    input:
        source=vendor/Native

    output:
        directory=build/ir/native

    summary:
        modules_total=27
        modules_success=27
        modules_failed=0
        records_total=12815

    // 可重复事件；错误、警告、模块结果均可用此结构表达。
    item:
        level=info // debug | info | warning | error
        code=module_built
        message="模块构建完成"
        module=scripts
        records=610
