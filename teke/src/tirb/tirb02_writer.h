#ifndef TIRB02_WRITER_H
#define TIRB02_WRITER_H
#include <stddef.h>
#include <stdint.h>
typedef enum { TIRB_NULL=0,TIRB_FALSE,TIRB_TRUE,TIRB_INT,TIRB_FLOAT,TIRB_STRING,TIRB_BYTES,TIRB_ARRAY,TIRB_MAP,TIRB_TYPED,TIRB_OPERATION,TIRB_RECORD } TirbKind;
typedef struct TirbValue TirbValue;
typedef struct { TirbValue *key,*value; } TirbPair;
struct TirbValue {
  TirbKind kind;
  const unsigned char *data; size_t size; int negative; /* INT magnitude LE; STRING/BYTES raw bytes */
  double f64;
  TirbValue **items; size_t count;
  TirbPair *pairs;
  unsigned typed_kind; /* 0 tuple, 1 list, 2 dict */
  uint64_t opcode; unsigned op_flags; uint64_t alias_index; int op_known;
  const unsigned char *op_name; size_t op_name_size; int64_t source_order;
  unsigned record_mode; const unsigned char **shapes; size_t *shape_sizes; size_t shape_count; TirbValue *record_value;
};
typedef struct { uint64_t numeric_code; const char **aliases; const char **teke_names; size_t alias_count; } TirbOpDef;
typedef struct { const unsigned char *catalogue_sha256,*profile_sha256,*syntax_sha256; } TirbHashes;
typedef struct { TirbValue *meta; TirbValue **records; size_t record_count; const TirbOpDef *opdefs; size_t opdef_count; TirbHashes hashes; size_t records_per_block; int compression_level; } TirbDocument;
int tirb02_read_memory(const char *path, TirbDocument **out_doc, char *error, size_t error_cap);
void tirb02_free_document(TirbDocument *doc);
int tirb02_write_memory(const char *path, const TirbDocument *doc, char *error, size_t error_cap);
#endif
