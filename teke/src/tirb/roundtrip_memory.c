#include "tirb02_writer.h"
#include <stdio.h>
int main(int argc,char**argv){if(argc!=3){fprintf(stderr,"usage: tirb02_roundtrip IN.tirb OUT.tirb\n");return 2;}TirbDocument*d=NULL;char err[256]={0};if(!tirb02_read_memory(argv[1],&d,err,sizeof(err))){fprintf(stderr,"read: %s\n",err);return 1;}if(!tirb02_write_memory(argv[2],d,err,sizeof(err))){fprintf(stderr,"write: %s\n",err);tirb02_free_document(d);return 1;}printf("C AST read/write PASS records=%zu opdefs=%zu\n",d->record_count,d->opdef_count);tirb02_free_document(d);return 0;}
