/* Per-process multi-head tactical neural policy (RED_TACTICS_V2).
 * Deterministic signed 64-bit fixed-point integer MLP (16 -> 24 ReLU -> 4 heads)
 * matching bots/brain_v2.py bit-for-bit. Opt-in via ADJOIN_TACTICS_MODEL and
 * ADJOIN_TACTICS_MODEL_SHA256; leaves RED_NEURAL_V1 untouched when unset.
 */
#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <openssl/sha.h>

#define RED_V2_IN 16
#define RED_V2_HID 24
#define RED_V2_HEADS 4
#define RED_V2_Q 1024
#define RED_V2_MAX_BYTES 32768

typedef struct {
    int center[RED_V2_IN];
    int scale[RED_V2_IN];
    int b1[RED_V2_HID];
    int w1[RED_V2_HID][RED_V2_IN];
    int b2[RED_V2_HEADS];
    int w2[RED_V2_HEADS][RED_V2_HID];
} RedTacticsV2;

static int RedV2_Int(char **cursor, int low, int high, int *out)
{
    char *s=*cursor, *end;
    while (isspace((unsigned char)*s)) ++s;
    errno=0;
    long v=strtol(s,&end,10);
    if (end==s || (*end && !isspace((unsigned char)*end)) || errno || v<low || v>high) return 0;
    *out=(int)v; *cursor=end; return 1;
}

static int RedV2_Parse(char *s, RedTacticsV2 *net)
{
    const char *header="RED_TACTICS_V2";
    size_t n=strlen(header);
    if (strncmp(s,header,n) || !isspace((unsigned char)s[n])) return 0;
    s+=n;
    int nin=0, nhid=0, nheads=0;
    if (!RedV2_Int(&s,RED_V2_IN,RED_V2_IN,&nin) ||
        !RedV2_Int(&s,RED_V2_HID,RED_V2_HID,&nhid) ||
        !RedV2_Int(&s,RED_V2_HEADS,RED_V2_HEADS,&nheads)) return 0;
    for (int j=0;j<RED_V2_IN;++j) if (!RedV2_Int(&s,-1073741824,1073741824,&net->center[j])) return 0;
    for (int j=0;j<RED_V2_IN;++j) if (!RedV2_Int(&s,1,1073741824,&net->scale[j])) return 0;
    for (int k=0;k<RED_V2_HID;++k) {
        if (!RedV2_Int(&s,-33554432,33554432,&net->b1[k])) return 0;
        for (int j=0;j<RED_V2_IN;++j) if (!RedV2_Int(&s,-16384,16384,&net->w1[k][j])) return 0;
    }
    for (int m=0;m<RED_V2_HEADS;++m) {
        if (!RedV2_Int(&s,-33554432,33554432,&net->b2[m])) return 0;
        for (int k=0;k<RED_V2_HID;++k) if (!RedV2_Int(&s,-16384,16384,&net->w2[m][k])) return 0;
    }
    while (isspace((unsigned char)*s)) ++s;
    return *s==0;
}

static void RedV2_Forward(const RedTacticsV2 *net, const int x[RED_V2_IN], int64_t out[RED_V2_HEADS])
{
    int z[RED_V2_IN];
    int64_t h[RED_V2_HID];
    for (int j=0;j<RED_V2_IN;++j) {
        int64_t diff=(int64_t)x[j]-(int64_t)net->center[j];
        int64_t v=(diff*RED_V2_Q)/net->scale[j];
        z[j]=v<-2048 ? -2048 : v>2048 ? 2048 : (int)v;
    }
    for (int k=0;k<RED_V2_HID;++k) {
        int64_t acc=net->b1[k];
        for (int j=0;j<RED_V2_IN;++j) acc+=(int64_t)net->w1[k][j]*z[j];
        acc/=RED_V2_Q;
        h[k]=acc<0 ? 0 : acc>32768 ? 32768 : acc;
    }
    for (int m=0;m<RED_V2_HEADS;++m) {
        int64_t acc=net->b2[m];
        for (int k=0;k<RED_V2_HID;++k) acc+=(int64_t)net->w2[m][k]*h[k];
        out[m]=acc;
    }
}

/* Hash the exact bounded bytes parsed so post-startup swaps cannot affect a match. */
static int RedV2_Load(const char *path, const char *expected, RedTacticsV2 *net, char digest[65])
{
    if (!path || !expected || strlen(expected)!=64) return 0;
    FILE *file=fopen(path,"rb");
    if (!file) return 0;
    char bytes[RED_V2_MAX_BYTES+1];
    size_t n=fread(bytes,1,sizeof(bytes),file);
    int ok=n>0 && n<=RED_V2_MAX_BYTES && !ferror(file) && !memchr(bytes,0,n);
    fclose(file);
    if (!ok) return 0;
    unsigned char hash[SHA256_DIGEST_LENGTH];
    if (!SHA256((unsigned char *)bytes,n,hash)) return 0;
    for (size_t i=0;i<sizeof(hash);++i) snprintf(digest+i*2,3,"%02x",hash[i]);
    bytes[n]=0;
    return !strcmp(digest,expected) && RedV2_Parse(bytes,net);
}

#ifndef RED_TACTICS_V2_TEST
static struct {
    RedTacticsV2 net;
    int loaded, rejected, trace, seq;
    int lastActs[RED_V2_HEADS];
    int hasLast;
    int x[RED_V2_IN];
    int64_t logits[RED_V2_HEADS];
    int acts[RED_V2_HEADS];
    int teachers[RED_V2_HEADS];
    flex_t nextLogAt;
    char digest[65];
} redV2;

static const char *RedV2_Model(void) { return redV2.loaded ? redV2.digest : "teacher"; }

static void RedV2_Configure(void)
{
    const char *path=getenv("ADJOIN_TACTICS_MODEL"), *expected=getenv("ADJOIN_TACTICS_MODEL_SHA256");
    const char *trace=getenv("ADJOIN_RED_TRACE");
    memset(&redV2,0,sizeof(redV2));
    redV2.trace=trace && !strcmp(trace,"1");
    if (path || expected) {
        redV2.loaded=RedV2_Load(path,expected,&redV2.net,redV2.digest);
        redV2.rejected=!redV2.loaded;
    }
    if (redV2.trace || path || expected) {
        fprintf(stderr,"BOT_TACTICS_V2_MODEL name=%s pid=%ld mode=%s model=%s status=%s\n",
            bot.name,(long)getpid(),
            redV2.loaded ? "learned" : redV2.rejected ? "fallback" : "teacher",
            RedV2_Model(), redV2.rejected ? "rejected" : "ready");
    }
}

static int RedV2_ClampInt(flex_t v, int lo, int hi)
{
    if (!isfinite(v)) return lo;
    int iv=(int)(v>=0 ? v+0.5f : v-0.5f);
    return iv<lo ? lo : iv>hi ? hi : iv;
}

/* Evaluate all 4 tactical heads on the current combat frame.
 * Head 0: pickup_vs_fight      (1=pickup, 0=fight)
 * Head 1: saber_aggression     (1=close-in aggressive/heavy, 0=evasive spacing)
 * Head 2: force_offense_bias   (1=aggressive offense Force, 0=conserve mana)
 * Head 3: carrier_evade_sprint (1=sprint home with flag, 0=duel pursuer)
 */
static void RedV2_EvalCombat(SithThing *self, SithThing *target, flex_t distance,
                             int teacherPickup, int teacherSaberAgg,
                             int teacherForceOff, int teacherCarrierEvade)
{
    if (!redV2.loaded && !redV2.trace) return;
    int idx=Red_RouteItem();
    SithThing *item=Bot_NavThing(idx);
    int itemDistMm=20000;
    if (item && idx>=0 && idx<BOT_NODES && !nav.unavailable[idx] && Bot_GearValue(self,idx)>0) {
        itemDistMm=RedV2_ClampInt(Bot_Distance(self->position,item->position)*1000.0f,0,20000);
    }
    rdVector3 toMe=Bot_Sub(self->position,target->position);
    flex_t horiz=Bot_Horizontal(toMe);
    flex_t closing=0.0f;
    if (horiz>0.01f) {
        closing=(target->physicsParams.vel.x*toMe.x+target->physicsParams.vel.y*toMe.y)/horiz;
    }
    int curWep=sithInventory_GetCurrentWeapon(self);
    int enemyWep=(target->playerInfo && target->playerInfo->rd_thing.model3) ?
        Bot_WeaponFromModel(target->playerInfo->rd_thing.model3) : 0;
    int carrying=(nav.ctf && nav.objective==BOT_OBJECTIVE_RETURN);
    int *x=redV2.x;
    x[0]=RedV2_ClampInt(self->actorParams.health,0,200);
    x[1]=RedV2_ClampInt(sithInventory_GetInventory(self,SITHBIN_SHIELDS),0,200);
    x[2]=RedV2_ClampInt(sithInventory_GetInventory(self,SITHBIN_FORCEMANA),0,400);
    x[3]=RedV2_ClampInt(distance*1000.0f,0,20000);
    x[4]=RedV2_ClampInt((target->position.z-self->position.z)*1000.0f,-10000,10000);
    x[5]=RedV2_ClampInt(closing*1000.0f,-10000,10000);
    x[6]=itemDistMm;
    x[7]=curWep;
    x[8]=enemyWep;
    x[9]=RedV2_ClampInt((flex_t)Red_Ammo(self,curWep),0,1000);
    x[10]=(Bot_HasWeapon(self,SITHBIN_LIGHTSABER) && !Bot_HasWeapon(self,SITHBIN_BRYARPISTOL)) ? 1 : 0;
    x[11]=bot.forceEnabled ? 1 : 0;
    x[12]=carrying ? 1 : 0;
    x[13]=(self->sector->flags&SITH_SECTOR_UNDERWATER) ? 1 : 0;
    x[14]=self->attach_flags ? 1 : 0;
    x[15]=bot.routeCount>bot.routePos ? (bot.routeCount-bot.routePos>128 ? 128 : bot.routeCount-bot.routePos) : 0;

    redV2.teachers[0]=teacherPickup ? 1 : 0;
    redV2.teachers[1]=teacherSaberAgg ? 1 : 0;
    redV2.teachers[2]=teacherForceOff ? 1 : 0;
    redV2.teachers[3]=teacherCarrierEvade ? 1 : 0;

    if (redV2.loaded) {
        RedV2_Forward(&redV2.net,x,redV2.logits);
        for (int m=0;m<RED_V2_HEADS;++m) redV2.acts[m]=redV2.logits[m]>=0 ? 1 : 0;
    } else {
        for (int m=0;m<RED_V2_HEADS;++m) {
            redV2.logits[m]=redV2.teachers[m] ? 1024 : -1024;
            redV2.acts[m]=redV2.teachers[m];
        }
    }

    int changed=!redV2.hasLast || memcmp(redV2.acts,redV2.lastActs,sizeof(redV2.acts))!=0;
    if (redV2.trace && (changed || bot.now>=redV2.nextLogAt)) {
        memcpy(redV2.lastActs,redV2.acts,sizeof(redV2.acts));
        redV2.hasLast=1;
        redV2.nextLogAt=bot.now+0.25f;
        fprintf(stderr,"BOT_TACTICS_V2 name=%s t=%.4f seq=%d life=%d "
            "f=%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d "
            "logits=%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 " "
            "act=%d,%d,%d,%d teacher=%d,%d,%d,%d model=%s game_ms=%u\n",
            bot.name,(double)bot.now,++redV2.seq,red.life,
            x[0],x[1],x[2],x[3],x[4],x[5],x[6],x[7],x[8],x[9],x[10],x[11],x[12],x[13],x[14],x[15],
            redV2.logits[0],redV2.logits[1],redV2.logits[2],redV2.logits[3],
            redV2.acts[0],redV2.acts[1],redV2.acts[2],redV2.acts[3],
            redV2.teachers[0],redV2.teachers[1],redV2.teachers[2],redV2.teachers[3],
            RedV2_Model(),(unsigned)sithTime_g_msecGameTime);
    }
}
#endif
