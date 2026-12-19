#ifndef TEKE_FST_H
#define TEKE_FST_H
#include <stddef.h>
#include <stdint.h>
#if defined(_WIN32)
# if defined(FST_BUILD_SHARED)
#  define FST_API __declspec(dllexport)
# else
#  define FST_API __declspec(dllimport)
# endif
#else
# define FST_API __attribute__((visibility("default")))
#endif
#ifdef __cplusplus
extern "C" {
#endif
typedef struct fst_document fst_document;
typedef struct fst_node fst_node;
typedef enum fst_status { FST_OK=0,FST_E_INVALID_ARGUMENT=1,FST_E_IO=2,FST_E_SYNTAX=3,FST_E_INCLUDE=4,FST_E_LIMIT=5,FST_E_NOMEM=6,FST_E_UNSUPPORTED=7 } fst_status;
typedef enum fst_node_kind { FST_NODE_SCALAR=0,FST_NODE_LIST=1,FST_NODE_BLOCK=2,FST_NODE_MAP=3,FST_NODE_ITEM_LIST=4 } fst_node_kind;
typedef struct fst_error { fst_status code; uint32_t line,column; char message[512]; } fst_error;
typedef struct fst_variable { const char *name_utf8,*value_utf8; } fst_variable;
typedef struct fst_options { uint32_t struct_size,flags,max_depth,max_nodes; const char *base_path_utf8; const fst_variable *variables; size_t variable_count; } fst_options;
FST_API uint32_t fst_abi_version(void);
FST_API fst_status fst_parse_memory(const char*,size_t,const fst_options*,fst_document**,fst_error*);
FST_API fst_status fst_parse_file(const char*,const fst_options*,fst_document**,fst_error*);
FST_API const fst_node *fst_root(const fst_document*);
FST_API void fst_document_free(fst_document*);
FST_API fst_node_kind fst_node_get_kind(const fst_node*);
FST_API const char *fst_node_name(const fst_node*,size_t*);
FST_API const char *fst_node_scalar(const fst_node*,size_t*);
FST_API size_t fst_node_child_count(const fst_node*);
FST_API const fst_node *fst_node_child_at(const fst_node*,size_t);
FST_API const fst_node *fst_node_find(const fst_node*,const char*);
FST_API size_t fst_node_list_count(const fst_node*);
FST_API const char *fst_node_list_value_at(const fst_node*,size_t,size_t*);
FST_API size_t fst_node_item_count(const fst_node*);
FST_API const fst_node *fst_node_item_at(const fst_node*,size_t);
FST_API fst_status fst_write_json(const fst_document*,char**,size_t*,fst_error*);
FST_API fst_status fst_write_fst(const fst_document*,char**,size_t*,fst_error*);
FST_API void fst_buffer_free(void*);
/* Compatibility ABI used by the previous Python ctypes frontend. */
FST_API char *fstc_check(const char*);
FST_API char *fstc_json(const char*,int);
FST_API char *fstc_dump(const char*);
FST_API char *fstc_from_json(const char*,const char*);
FST_API void fstc_free(void*);
#ifdef __cplusplus
}
#endif
#endif
