/* TIRB 0.2 C11 structural/value reader. Build: cc -std=c11 -O2 tirb02_reader.c -lz -o tirb02_reader */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#define HDR 44u
#define DIRENT 40u
#define MAX_SECTIONS 32u
#define MAX_DEPTH 2048u
#define MAX_ITEMS 10000000u
#define MAX_RAW_BLOCK (256u*1024u*1024u)
typedef struct { char type[5]; uint64_t off,stored,raw; uint32_t flags,crc; } Sec;
typedef struct { uint64_t code; uint64_t aliases; } OpCode;
typedef struct { char **s; size_t n; } Pool;
static uint16_t rd16(const unsigned char*p){return (uint16_t)p[0]|((uint16_t)p[1]<<8);} 
static uint32_t rd32(const unsigned char*p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);} 
static uint64_t rd64(const unsigned char*p){return (uint64_t)rd32(p)|((uint64_t)rd32(p+4)<<32);} 
static uint32_t crc32_local(const unsigned char*s,size_t n){uint32_t c=~0u;for(size_t i=0;i<n;i++){c^=s[i];for(int k=0;k<8;k++)c=(c>>1)^((0u-(c&1u))&0xedb88320u);}return ~c;}
static int uvar(const unsigned char*b,size_t n,size_t*p,uint64_t*out){uint64_t v=0;unsigned sh=0;while(*p<n&&sh<64){unsigned char c=b[(*p)++];if(sh==63&&(c&0x7e))return 0;v|=(uint64_t)(c&127)<<sh;if(!(c&128)){*out=v;return 1;}sh+=7;}return 0;}
static int blob(const unsigned char*b,size_t n,size_t*p,const unsigned char**v,size_t*len){uint64_t z;if(!uvar(b,n,p,&z)||z>SIZE_MAX||z>n-*p)return 0;*v=b+*p;*len=(size_t)z;*p+=(size_t)z;return 1;}
static int utf8_valid(const unsigned char*s,size_t n){size_t i=0;while(i<n){unsigned c=s[i++];if(c<0x80)continue;unsigned need=(c>=0xC2&&c<=0xDF)?1:(c>=0xE0&&c<=0xEF)?2:(c>=0xF0&&c<=0xF4)?3:99;if(need==99||i+need>n)return 0;for(unsigned j=0;j<need;j++)if((s[i++]&0xC0)!=0x80)return 0;}return 1;}
static void pool_free(Pool*p){for(size_t i=0;i<p->n;i++)free(p->s[i]);free(p->s);p->s=NULL;p->n=0;}
static int pool_read(const unsigned char*b,size_t n,size_t*pos,Pool*p){uint64_t count;if(!uvar(b,n,pos,&count)||count>MAX_ITEMS)return 0;p->s=(char**)calloc((size_t)count,sizeof(char*));if(count&&!p->s)return 0;p->n=(size_t)count;for(size_t i=0;i<p->n;i++){const unsigned char*v;size_t z;if(!blob(b,n,pos,&v,&z)||!utf8_valid(v,z))return 0;p->s[i]=(char*)malloc(z+1);if(!p->s[i])return 0;memcpy(p->s[i],v,z);p->s[i][z]=0;}return 1;}
static int opct_find(const OpCode*ops,size_t n,uint64_t code,uint64_t*aliases){for(size_t i=0;i<n;i++)if(ops[i].code==code){*aliases=ops[i].aliases;return 1;}return 0;}
static int value_check(const unsigned char*b,size_t n,size_t*p,unsigned depth,const Pool*pool,const OpCode*ops,size_t nops){if(depth>MAX_DEPTH||*p>=n)return 0;unsigned tag=b[(*p)++];uint64_t z;
 switch(tag){case 0:case 1:case 2:return 1;
 case 3:case 4:case 7:{const unsigned char*v;size_t len;if(!blob(b,n,p,&v,&len))return 0;return 1;}
 case 5:if(n-*p<8)return 0;*p+=8;return 1;
 case 6:{const unsigned char*v;size_t len;return blob(b,n,p,&v,&len)&&utf8_valid(v,len);}
 case 10:if(!uvar(b,n,p,&z)||z>=pool->n)return 0;return 1;
 case 8:case 9:case 11:{unsigned kind=255;if(tag==11){if(*p>=n)return 0;kind=b[(*p)++];if(kind>2)return 0;}if(!uvar(b,n,p,&z)||z>MAX_ITEMS)return 0;uint64_t total=z*((tag==9||(tag==11&&kind==2))?2:1);for(uint64_t i=0;i<total;i++)if(!value_check(b,n,p,depth+1,pool,ops,nops))return 0;return 1;}
 case 12:{if(*p>=n)return 0;unsigned mode=b[(*p)++];if(mode==1){const unsigned char*v;size_t len;if(!blob(b,n,p,&v,&len)||!utf8_valid(v,len))return 0;}else if(mode==0){uint64_t code,alias,aliases;if(!uvar(b,n,p,&code)||*p>=n)return 0;(*p)++;if(!uvar(b,n,p,&alias)||!opct_find(ops,nops,code,&aliases)||alias>=aliases)return 0;}else return 0;if(!uvar(b,n,p,&z)||z>MAX_ITEMS)return 0;for(uint64_t i=0;i<z;i++)if(!value_check(b,n,p,depth+1,pool,ops,nops))return 0;/* source_order ZigZag */if(!uvar(b,n,p,&z))return 0;return 1;}
 case 13:{if(*p>=n)return 0;unsigned mode=b[(*p)++];if(mode>4)return 0;if(mode>=1&&mode<=3){if(!uvar(b,n,p,&z)||z>4)return 0;for(uint64_t i=0;i<z;i++){const unsigned char*v;size_t len;if(!blob(b,n,p,&v,&len))return 0;}}return value_check(b,n,p,depth+1,pool,ops,nops);}
 default:return 0;}}
static unsigned char*load_file(const char*path,size_t*n){FILE*f=fopen(path,"rb");if(!f)return NULL;if(fseek(f,0,SEEK_END)){fclose(f);return NULL;}long z=ftell(f);if(z<0){fclose(f);return NULL;}rewind(f);unsigned char*b=(unsigned char*)malloc((size_t)z);if(!b||fread(b,1,(size_t)z,f)!=(size_t)z){free(b);fclose(f);return NULL;}fclose(f);*n=(size_t)z;return b;}
static Sec*sec_find(Sec*s,size_t n,const char*name){for(size_t i=0;i<n;i++)if(!strcmp(s[i].type,name))return &s[i];return NULL;}
static int opct_read(const unsigned char*b,size_t n,OpCode**out,size_t*count){if(n<100||memcmp(b,"OPC2",4))return 0;size_t p=100;uint64_t c;if(!uvar(b,n,&p,&c)||c>100000)return 0;OpCode*a=(OpCode*)calloc((size_t)c,sizeof(OpCode));if(c&&!a)return 0;for(size_t i=0;i<(size_t)c;i++){uint64_t code,na;if(!uvar(b,n,&p,&code)||!uvar(b,n,&p,&na)||na>100000){free(a);return 0;}a[i].code=code;a[i].aliases=na;for(uint64_t j=0;j<na;j++){const unsigned char*v;size_t z;if(!blob(b,n,&p,&v,&z)||!utf8_valid(v,z)||!blob(b,n,&p,&v,&z)||!utf8_valid(v,z)){free(a);return 0;}}}if(p!=n){free(a);return 0;}*out=a;*count=(size_t)c;return 1;}
static int check_file(const unsigned char*b,size_t n,uint64_t*record_count,uint64_t*block_count){if(n<HDR||memcmp(b,"TIRB",4)||rd16(b+4)!=2||rd16(b+6)!=HDR||rd64(b+32)!=n||crc32_local(b,40)!=rd32(b+40))return 0;uint32_t ns=rd32(b+12);uint64_t doff=rd64(b+16),ds=rd64(b+24);if(!ns||ns>MAX_SECTIONS||ds!=(uint64_t)ns*DIRENT||doff>n||ds>n-doff)return 0;Sec secs[MAX_SECTIONS];for(uint32_t i=0;i<ns;i++){const unsigned char*q=b+doff+(uint64_t)i*DIRENT;memcpy(secs[i].type,q,4);secs[i].type[4]=0;secs[i].flags=rd32(q+4);secs[i].off=rd64(q+8);secs[i].stored=rd64(q+16);secs[i].raw=rd64(q+24);secs[i].crc=rd32(q+32);if(secs[i].flags>1||secs[i].raw>MAX_RAW_BLOCK||secs[i].off>n||secs[i].stored>n-secs[i].off||(!secs[i].flags&&secs[i].stored!=secs[i].raw)||crc32_local(b+secs[i].off,(size_t)secs[i].stored)!=secs[i].crc)return 0;}
 Sec*meta=sec_find(secs,ns,"META"),*opct=sec_find(secs,ns,"OPCT"),*ri=sec_find(secs,ns,"RIDX"),*bi=sec_find(secs,ns,"BIDX"),*bl=sec_find(secs,ns,"BLKS");if(!meta||!opct||!ri||!bi||!bl||ri->stored%16||bi->stored%40)return 0;
 OpCode*ops=NULL;size_t nops=0;if(!opct_read(b+opct->off,(size_t)opct->stored,&ops,&nops))return 0;
 Pool empty={0};size_t p=0;unsigned char*meta_raw=NULL;const unsigned char*meta_data=b+meta->off;size_t meta_size=(size_t)meta->stored;if(meta->flags==1){meta_raw=(unsigned char*)malloc((size_t)meta->raw? (size_t)meta->raw:1);if(!meta_raw){free(ops);return 0;}uLongf mz=(uLongf)meta->raw;int zr=uncompress(meta_raw,&mz,meta_data,(uLong)meta->stored);if(zr!=Z_OK||mz!=meta->raw){free(meta_raw);free(ops);return 0;}meta_data=meta_raw;meta_size=(size_t)meta->raw;}int meta_ok=value_check(meta_data,meta_size,&p,0,&empty,ops,nops)&&p==meta_size;free(meta_raw);if(!meta_ok){free(ops);return 0;}
 uint64_t nr=ri->stored/16,nb=bi->stored/40;if(nb>nr+1){free(ops);return 0;}
 for(uint64_t k=0;k<nb;k++){const unsigned char*q=b+bi->off+k*40;uint32_t first=rd32(q),count=rd32(q+4),pool_len=rd32(q+8),raw_len=rd32(q+12);uint64_t off=rd64(q+16),stored=rd64(q+24);uint32_t crc=rd32(q+32),codec=rd32(q+36);if(!count||raw_len>MAX_RAW_BLOCK||off>bl->stored||stored>bl->stored-off){free(ops);return 0;}unsigned char*raw=(unsigned char*)malloc(raw_len?raw_len:1);if(!raw){free(ops);return 0;}if(codec==1){uLongf dest=raw_len;int zr=uncompress(raw,&dest,b+bl->off+off,(uLong)stored);if(zr!=Z_OK||dest!=raw_len){free(raw);free(ops);return 0;}}else if(codec==0&&stored==raw_len)memcpy(raw,b+bl->off+off,raw_len);else{free(raw);free(ops);return 0;}if(crc32_local(raw,raw_len)!=crc){free(raw);free(ops);return 0;}Pool pool={0};p=0;if(!pool_read(raw,raw_len,&p,&pool)||p!=pool_len){pool_free(&pool);free(raw);free(ops);return 0;}for(uint32_t j=0;j<count;j++){uint64_t idx=(uint64_t)first+j;if(idx>=nr){pool_free(&pool);free(raw);free(ops);return 0;}const unsigned char*r=b+ri->off+idx*16;uint32_t rb=rd32(r),ro=rd32(r+4),rl=rd32(r+8);if(rb!=k||ro>raw_len||rl>raw_len-ro||ro<pool_len){pool_free(&pool);free(raw);free(ops);return 0;}size_t vp=ro;if(!value_check(raw,ro+rl,&vp,0,&pool,ops,nops)||vp!=(size_t)ro+rl){pool_free(&pool);free(raw);free(ops);return 0;}}pool_free(&pool);free(raw);}
 free(ops);*record_count=nr;*block_count=nb;return 1;}
int main(int argc,char**argv){if(argc!=2){fprintf(stderr,"usage: tirb02_reader FILE.tirb\n");return 2;}size_t n=0;unsigned char*b=load_file(argv[1],&n);if(!b){perror(argv[1]);return 2;}uint64_t records=0,blocks=0;int ok=check_file(b,n,&records,&blocks);free(b);if(!ok){fprintf(stderr,"TIRB 0.2 INVALID\n");return 1;}printf("TIRB 0.2 OK records=%llu blocks=%llu bytes=%zu\n",(unsigned long long)records,(unsigned long long)blocks,n);return 0;}
