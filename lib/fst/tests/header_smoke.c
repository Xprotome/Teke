/* Compile-only contract check for the public FST C header. */
#include "fst.h"

#include <stddef.h>
#include <stdint.h>

int main(void) {
    const char source[] = "FST/1.1.2\nname=header-smoke\n";
    fst_document *document = NULL;
    fst_error error = {0};
    fst_options options = {0};
    fst_variable variable = {"key", "value"};
    const fst_node *root = NULL;
    const fst_node *node = NULL;
    fst_node_kind kind = FST_NODE_SCALAR;
    fst_status status = FST_OK;
    char *buffer = NULL;
    size_t length = 0;

    options.struct_size = (uint32_t)sizeof(options);
    options.variables = &variable;
    options.variable_count = 1;

    status = fst_abi_version() == UINT32_C(0x00010000)
        ? fst_parse_memory(source, sizeof(source) - 1, &options, &document, &error)
        : FST_E_UNSUPPORTED;
    root = fst_root(document);
    node = fst_node_find(root, "name");
    kind = fst_node_get_kind(node);
    (void)fst_node_name(node, &length);
    (void)fst_node_scalar(node, &length);
    (void)fst_node_child_count(node);
    (void)fst_node_child_at(node, 0);
    (void)fst_node_list_count(node);
    (void)fst_node_list_value_at(node, 0, &length);
    (void)fst_node_item_count(node);
    (void)fst_node_item_at(node, 0);
    (void)fst_write_json(document, &buffer, &length, &error);
    fst_buffer_free(buffer);
    buffer = NULL;
    (void)fst_write_fst(document, &buffer, &length, &error);
    fst_buffer_free(buffer);
    fst_document_free(document);

    /* Keep the legacy compatibility declarations in the compile contract. */
    buffer = fstc_check(source);
    fstc_free(buffer);
    buffer = fstc_json(source, 0);
    fstc_free(buffer);
    buffer = fstc_dump(source);
    fstc_free(buffer);
    buffer = fstc_from_json("{}", "FST/1.1.2");
    fstc_free(buffer);

    return (int)status + (int)kind;
}
