/* REVIEW CANDIDATE: fixed source-parity worker, no deployment/approval API.
 * ASCII canonical JSON subset only: no escaped/non-ASCII strings, floating
 * point or negative numbers. Producers use plain ASCII keys/IDs/store paths.
 */
#define _GNU_SOURCE
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <time.h>
#include <errno.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include <openssl/sha.h>

#define REG_MAX 262144
#define TOK_MAX 10000
#define MAX_TIME INT64_C(8640000000000000)
typedef enum { OBJ, ARR, STR, NUM, NIL, BOOL } Kind;
typedef struct { Kind kind; int first,next; const char *s; size_t n; int64_t number; } Tok;
typedef struct { const char *s; size_t n,pos; Tok t[TOK_MAX]; int count; } Json;
static Json reg,req;
static char regbuf[REG_MAX+1],reqbuf[1025],canonical[REG_MAX+1];
static const char *keys[4]={"agent0Source","inventoryCompatibility","credentialReader","serviceWiring"};
static int64_t mono_limit;
static int64_t millis(clockid_t which) { struct timespec t; if(clock_gettime(which,&t)) return -1; return (int64_t)t.tv_sec*1000+t.tv_nsec/1000000; }
static int alive(void) { int64_t n=millis(CLOCK_MONOTONIC); return n>=0 && n<mono_limit; }
static int eq(const Tok *t,const char *s) { return t->kind==STR && t->n==strlen(s) && !memcmp(t->s,s,t->n); }
static int same(const Tok *a,const Tok *b) { return a->kind==STR && b->kind==STR && a->n==b->n && !memcmp(a->s,b->s,a->n); }
static void space(Json *j) { while(j->pos<j->n && j->s[j->pos]!=0 && strchr(" \t\r\n",j->s[j->pos])) j->pos++; }
static int alloc_tok(Json *j,Kind k) { if(j->count>=TOK_MAX) return -1; int i=j->count++; j->t[i]=(Tok){.kind=k,.first=-1,.next=-1}; return i; }
static int parse_value(Json *,unsigned);
static int parse_string(Json *j) {
 if(j->pos>=j->n || j->s[j->pos++]!='"') return -1;
 size_t start=j->pos;
 while(j->pos<j->n && j->s[j->pos]!='"') {
  unsigned char c=(unsigned char)j->s[j->pos++];
  if(c<32 || c>126 || c=='\\') return -1;
 }
 if(j->pos>=j->n) return -1;
 int i=alloc_tok(j,STR); if(i<0) return -1;
 j->t[i].s=j->s+start;j->t[i].n=j->pos-start;j->pos++;return i;
}
static int parse_container(Json *j,unsigned depth,Kind kind) {
 if(depth>8) return -1;
 char end=kind==OBJ?'}':']';j->pos++;int id=alloc_tok(j,kind),last=-1;
 if(id<0) return -1;
 space(j);if(j->pos<j->n && j->s[j->pos]==end) { j->pos++;return id; }
 for(;;) {
  int item;
  if(kind==OBJ) {
   item=parse_string(j);if(item<0)return -1;
   for(int k=j->t[id].first;k>=0;k=j->t[j->t[k].next].next) if(same(&j->t[k],&j->t[item])) return -1;
   space(j);if(j->pos>=j->n || j->s[j->pos++]!=':')return -1;
   space(j);int value=parse_value(j,depth+1);if(value<0)return -1;j->t[item].next=value;
   if(last>=0)j->t[last].next=item;else j->t[id].first=item;last=value;
  } else {
   item=parse_value(j,depth+1);if(item<0)return -1;
   if(last>=0)j->t[last].next=item;else j->t[id].first=item;last=item;
  }
  space(j);if(j->pos>=j->n)return -1;
  char c=j->s[j->pos++];if(c==end)return id;if(c!=',')return -1;space(j);
 }
}
static int parse_value(Json *j,unsigned depth) {
 if(j->pos>=j->n || depth>8)return -1;
 char c=j->s[j->pos];if(c=='"')return parse_string(j);
 if(c=='{' || c=='[')return parse_container(j,depth,c=='{'?OBJ:ARR);
 if(c>='0' && c<='9') {
  size_t start=j->pos;int64_t value=0;
  do { int digit=j->s[j->pos]-'0';if(value>(MAX_TIME-digit)/10)return -1;value=value*10+digit;j->pos++; }
  while(j->pos<j->n && j->s[j->pos]>='0' && j->s[j->pos]<='9');
  if(j->pos-start>1 && c=='0')return -1;
  int id=alloc_tok(j,NUM);if(id<0)return -1;j->t[id].number=value;j->t[id].s=j->s+start;j->t[id].n=j->pos-start;return id;
 }
 struct {const char *word;Kind kind;} words[]={{"null",NIL},{"true",BOOL},{"false",BOOL}};
 for(unsigned i=0;i<3;i++){size_t n=strlen(words[i].word);if(j->n-j->pos>=n && !memcmp(j->s+j->pos,words[i].word,n)){j->pos+=n;return alloc_tok(j,words[i].kind);}}
 return -1;
}
static int parse(Json *j,const char *data,size_t n) {
 *j=(Json){.s=data,.n=n};space(j);int root=parse_value(j,0);space(j);return root==0 && j->pos==j->n;
}
static int count_children(Json *j,int id) { int n=0;for(int k=j->t[id].first;k>=0;k=j->t[k].next)n++;return n; }
static int field(Json *j,int obj,const char *key) {
 if(obj<0 || j->t[obj].kind!=OBJ)return -1;
 for(int k=j->t[obj].first;k>=0;k=j->t[j->t[k].next].next)if(eq(&j->t[k],key))return j->t[k].next;
 return -1;
}
static int members(Json *j,int obj) { return j->t[obj].kind==OBJ?count_children(j,obj)/2:-1; }
static int number(Json *j,int obj,const char *name,int64_t *out) {int k=field(j,obj,name);if(k<0 || j->t[k].kind!=NUM)return 0;*out=j->t[k].number;return 1;}
static int hex(const Tok *t) {if(t->kind!=STR || t->n!=64)return 0;for(size_t i=0;i<64;i++)if(!strchr("0123456789abcdef",t->s[i]))return 0;return 1;}
static void digest(const void *s,size_t n,char out[65]) {
 unsigned char h[SHA256_DIGEST_LENGTH];SHA256_CTX ctx;
 SHA256_Init(&ctx);SHA256_Update(&ctx,s,n);SHA256_Final(h,&ctx);
 static const char alphabet[]="0123456789abcdef";
 for(size_t i=0;i<32;i++){out[2*i]=alphabet[h[i]>>4];out[2*i+1]=alphabet[h[i]&15];}out[64]=0;
}
static int append(char c,size_t *used) {if(*used>=REG_MAX)return 0;canonical[(*used)++]=c;return 1;}
static int serialize(Json *j,int id,size_t *used) {
 Tok *t=&j->t[id];
 if(t->kind==ARR){if(!append('[',used))return 0;int first=1;for(int k=t->first;k>=0;k=j->t[k].next){if(!first && !append(',',used))return 0;first=0;if(!serialize(j,k,used))return 0;}return append(']',used);}
 if(t->kind==STR){if(!append('"',used))return 0;for(size_t i=0;i<t->n;i++)if(!append(t->s[i],used))return 0;return append('"',used);}
 if(t->kind==NIL){for(const char *s="null";*s;s++)if(!append(*s,used))return 0;return 1;}
 return 0; /* pins have only arrays/strings/null, no object/number */
}
static int copy_string(const Tok *t,char *out,size_t cap) {if(t->kind!=STR || t->n>=cap)return 0;memcpy(out,t->s,t->n);out[t->n]=0;return 1;}
static int path_valid(const Tok *t) {
 char p[513];if(!copy_string(t,p,sizeof p) || strncmp(p,"/nix/store/",11))return 0;
 size_t n=strlen(p);if(n<47)return 0;
 for(size_t i=11;i<43;i++)if(!strchr("0123456789abcdfghijklmnpqrsvwxyz",p[i]))return 0;
 if(p[43]!='-')return 0;
 char *slash=strchr(p+44,'/');if(!slash || slash==p+44 || !slash[1])return 0;
 for(char *q=p+44;*q;q++)if(!strchr("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+._?=-/",*q))return 0;
 const char *part=p+1;
 for(const char *q=p+1;;q++)if(*q=='/' || !*q){size_t size=(size_t)(q-part);if(!size || (size==1&&part[0]=='.') || (size==2&&part[0]=='.'&&part[1]=='.'))return 0;if(!*q)break;part=q+1;}
 return 1;
}
/* Open every component no-follow; regular-only, bounded, no FIFO/device I/O. */
static int open_safe(const char *path,int directory) {
 if(path[0]!='/' || strlen(path)>512)return -1;
 char tmp[513];strcpy(tmp,path);int fd=open("/",O_RDONLY|O_DIRECTORY|O_CLOEXEC);if(fd<0)return -1;
 char *save=NULL,*part=strtok_r(tmp+1,"/",&save);
 if(!part){close(fd);return -1;}
 while(part){char *next=strtok_r(NULL,"/",&save);if(!strcmp(part,".")||!strcmp(part,"..")){close(fd);return -1;}
  int flags=O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK;if(next||directory)flags|=O_DIRECTORY;
  int other=openat(fd,part,flags);close(fd);if(other<0)return -1;fd=other;part=next;
 }return fd;
}
static int read_file(const char *path,char *out,size_t cap,size_t *length) {
 int fd=open_safe(path,0);if(fd<0)return 0;struct stat st;
 if(fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_size<0||(uint64_t)st.st_size>cap){close(fd);return 0;}
 size_t n=0;int ok=0;
 while(n<=cap && alive()){ssize_t got=read(fd,out+n,cap+1-n);if(got<0 && errno==EINTR)continue;if(got<0)break;if(!got){ok=1;break;}n+=(size_t)got;}
 close(fd);if(!ok||n>cap)return 0;*length=n;out[n]=0;return 1;
}
static int registry_valid(int *references,int64_t *uid) {
 int64_t version;
 if(members(&reg,0)!=3 || !number(&reg,0,"version",&version)||version!=1 || !number(&reg,0,"receiverUid",uid)||*uid!=1000)return 0;
 int refs=field(&reg,0,"references");if(refs<0 || reg.t[refs].kind!=OBJ || members(&reg,refs)<1 || members(&reg,refs)>100)return 0;
 for(int key=reg.t[refs].first;key>=0;key=reg.t[reg.t[key].next].next){
  int pins=reg.t[key].next;if(!hex(&reg.t[key]) || reg.t[pins].kind!=ARR || count_children(&reg,pins)!=4)return 0;
  int pin=reg.t[pins].first;
  for(int i=0;i<4;i++,pin=reg.t[pin].next){
   if(reg.t[pin].kind!=ARR || count_children(&reg,pin)!=4)return 0;
   int name=reg.t[pin].first,path=reg.t[name].next,expected=reg.t[path].next,admitted=reg.t[expected].next;
   if(!eq(&reg.t[name],keys[i]) || !path_valid(&reg.t[path]) || !(hex(&reg.t[expected])||reg.t[expected].kind==NIL) || !(hex(&reg.t[admitted])||reg.t[admitted].kind==NIL))return 0;
  }
  size_t n=0;char h[65];if(!serialize(&reg,pins,&n))return 0;digest(canonical,n,h);if(!eq(&reg.t[key],h))return 0;
 }
 *references=refs;return 1;
}
static int wait_fd(int fd,short events) {
 for(;;){int64_t left=mono_limit-millis(CLOCK_MONOTONIC);struct pollfd p={.fd=fd,.events=events};int n=poll(&p,1,left>0?(int)left:0);if(n<0&&errno==EINTR)continue;return n>0 && (p.revents&events);}
}
static void emit(const char *out) {
 size_t n=strlen(out),at=0;if(n>4096)return;
 while(at<n && wait_fd(1,POLLOUT)){ssize_t sent=send(1,out+at,n-at,MSG_DONTWAIT|MSG_NOSIGNAL);if(sent<0&&(errno==EINTR||errno==EAGAIN))continue;if(sent<=0)return;at+=(size_t)sent;}
}
static int limits(void) {
 struct {int resource;rlim_t limit;} r[]={{RLIMIT_CORE,0},{RLIMIT_FSIZE,0},{RLIMIT_CPU,1},{RLIMIT_AS,128*1024*1024},{RLIMIT_NOFILE,32}};
 for(size_t i=0;i<sizeof r/sizeof r[0];i++){struct rlimit value={r[i].limit,r[i].limit};if(setrlimit(r[i].resource,&value))return 0;}return 1;
}
#ifndef PARSER_TEST
int main(int argc,char **argv) {
 (void)argv;if(argc!=1)return 2;clearenv();umask(077);signal(SIGPIPE,SIG_IGN);
#ifdef SYS_close_range
 if(syscall(SYS_close_range,3,UINT_MAX,0)<0)
#endif
 for(int fd=3;fd<65536;fd++)close(fd);
 mono_limit=millis(CLOCK_MONOTONIC)+1000;
 const char *error="SOURCE_CHECK_FAILED";size_t bytes=0;int refs=-1;int64_t receiver_uid;
 if(!limits() || !read_file("/registry.json",regbuf,REG_MAX,&bytes) || !parse(&reg,regbuf,bytes) || !registry_valid(&refs,&receiver_uid))goto failure;
 struct ucred peer;socklen_t size=sizeof peer;
 if(getsockopt(0,SOL_SOCKET,SO_PEERCRED,&peer,&size) || size!=sizeof peer || peer.uid!=(uid_t)receiver_uid){error="PEER_DENIED";goto failure;}
 error="INPUT_INVALID";size_t used=0;
 while(used<=1024){if(!wait_fd(0,POLLIN)){error="DEADLINE_EXCEEDED";goto failure;}
  ssize_t got=recv(0,reqbuf+used,1025-used,MSG_DONTWAIT);if(got<0&&(errno==EAGAIN||errno==EINTR))continue;if(got<=0)goto failure;used+=(size_t)got;
  char *newline=memchr(reqbuf,'\n',used);if(newline){if(used>1024 || newline!=reqbuf+used-1 || memchr(reqbuf,'\n',used-1))goto failure;break;}
  if(used>=1024)goto failure;
 }
 if(!parse(&req,reqbuf,used) || members(&req,0)!=5)goto failure;
 int64_t version,expiry,until,now=millis(CLOCK_REALTIME);
 int ref=field(&req,0,"referenceId"),nonce=field(&req,0,"claimNonce");
 if(!number(&req,0,"version",&version)||version!=1||ref<0||nonce<0||!hex(&req.t[ref])||!hex(&req.t[nonce]))goto failure;
 error="DEADLINE_EXCEEDED";
 if(!number(&req,0,"expiresAt",&expiry)||!number(&req,0,"workUntil",&until)||now<0||expiry<=now||expiry>now+900000||until<=now||until>expiry||until>now+1500||!alive())goto failure;
 char reference[65],claim[65];copy_string(&req.t[ref],reference,sizeof reference);copy_string(&req.t[nonce],claim,sizeof claim);
 int pins=field(&reg,refs,reference);error="REFERENCE_NOT_REGISTERED";if(pins<0)goto failure;
 const char *verdicts[4];int pin=reg.t[pins].first;
 for(int i=0;i<4;i++,pin=reg.t[pin].next){
  int name=reg.t[pin].first,path=reg.t[name].next,expected=reg.t[path].next,admitted=reg.t[expected].next;char filename[513],root[513];copy_string(&reg.t[path],filename,sizeof filename);strcpy(root,filename);char *slash=strchr(root+44,'/');if(!slash)goto failure;*slash=0;
  int fd=open_safe(root,1);if(fd<0)goto failure;close(fd);
  error="DEADLINE_EXCEEDED";if(millis(CLOCK_REALTIME)>=until || !alive())goto failure;
  char data[8194],actual[65];size_t n;
  if(!read_file(filename,data,8192,&n)||reg.t[expected].kind==NIL||reg.t[admitted].kind==NIL)verdicts[i]="unverified";
  else {digest(data,n,actual);verdicts[i]=!eq(&reg.t[admitted],actual)?"unverified":eq(&reg.t[expected],actual)?"match":"differs";}
  error="REFERENCE_NOT_REGISTERED";
 }
 error="DEADLINE_EXCEEDED";if(millis(CLOCK_REALTIME)>=until || !alive())goto failure;
 char output[1024];int n=snprintf(output,sizeof output,"{\"version\":1,\"referenceId\":\"%s\",\"claimNonce\":\"%s\",\"checks\":{\"agent0Source\":\"%s\",\"inventoryCompatibility\":\"%s\",\"credentialReader\":\"%s\",\"serviceWiring\":\"%s\"}}\n",reference,claim,verdicts[0],verdicts[1],verdicts[2],verdicts[3]);
 if(n>0&&(size_t)n<sizeof output)emit(output);
 return 0;
 failure: {char out[128];snprintf(out,sizeof out,"{\"version\":1,\"code\":\"%s\"}\n",error);emit(out);return 0;}
}
#else
/* Isolated parser harness ONLY; not present in production ELF or closure. */
int main(void){size_t n=fread(regbuf,1,REG_MAX+1,stdin);if(n>REG_MAX)return 2;if(!parse(&reg,regbuf,n))return 1;return 0;}
#endif
