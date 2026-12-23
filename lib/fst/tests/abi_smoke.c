#include "fst.h"
#include <assert.h>
#include <string.h>
int main(void) {
    const char source[] = "FST/1.1.2\nname=abi\ncount=7\n";
    fst_document *doc = 0;
    fst_error error = {0};
    assert(fst_abi_version() == 0x00010000u);
    assert(fst_parse_memory(source, sizeof(source)-1, 0, &doc, &error) == FST_OK);
    const fst_node *root = fst_root(doc);
    const fst_node *name = fst_node_find(root, "name");
    size_t length = 0;
    assert(name && fst_node_get_kind(name) == FST_NODE_SCALAR);
    assert(strcmp(fst_node_scalar(name, &length), "abi") == 0 && length == 3);
    char *json = 0;
    assert(fst_write_json(doc, &json, &length, &error) == FST_OK);
    assert(strstr(json, "\"name\": \"abi\""));
    fst_buffer_free(json);
    fst_document_free(doc);
    return 0;
}
