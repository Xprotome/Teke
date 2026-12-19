#include "tirb02_writer.h"
#include <stdio.h>
#include <string.h>
#define S(x) (const unsigned char*)(x),sizeof(x)-1
static TirbValue str(const char*x){TirbValue v={0};v.kind=TIRB_STRING;v.data=(const unsigned char*)x;v.size=strlen(x);return v;}
static TirbValue map(TirbPair*p,size_t n){TirbValue v={0};v.kind=TIRB_MAP;v.pairs=p;v.count=n;return v;}
int main(void){TirbValue k0=str("ir_version"),v0=str("1.0.0"),k1=str("module_id"),v1=str("smoke_test");TirbPair mp[]={{&k0,&v0},{&k1,&v1}};TirbValue meta=map(mp,2);
TirbValue idk=str("identity"),semk=str("semantic"),domaink=str("domain"),domainv=str("warband_native"),nsk=str("namespace"),nsv=str("smoke_test"),namek=str("name"),namev=str("one"),payloadk=str("payload"),payloadv=str("hello");TirbPair idp[]={{&domaink,&domainv},{&nsk,&nsv},{&namek,&namev}};TirbValue id=map(idp,3);TirbPair semp[]={{&payloadk,&payloadv}};TirbValue sem=map(semp,1);TirbPair rp[]={{&idk,&id},{&semk,&sem}};TirbValue rm=map(rp,2);TirbValue rec={0};rec.kind=TIRB_RECORD;rec.record_mode=0;rec.record_value=&rm;TirbValue*records[]={&rec};unsigned char h[32]={0};TirbDocument d={0};d.meta=&meta;d.records=records;d.record_count=1;d.hashes.catalogue_sha256=h;d.hashes.profile_sha256=h;d.hashes.syntax_sha256=h;d.records_per_block=64;d.compression_level=6;char err[256]={0};if(!tirb02_write_memory("/tmp/tirb02_c_writer_smoke.tirb",&d,err,sizeof(err))){fprintf(stderr,"writer: %s\n",err);return 1;}puts("C writer PASS");return 0;}
