/* Linked controller fixture for the temporary QA client. Run as a separate process before engine startup. */
#include "AI/jkBot.c"
#include <stdio.h>
#include <stdlib.h>
static int tests;
#define CHECK(x) do { ++tests; if (!(x)) {fprintf(stderr,"FAIL %d line %u %s\n",tests,(unsigned)__LINE__,#x); _Exit(71);} } while(0)
static SithWorld world;
static SithSector sectors[794];
static SithThing things[35];
static void grant(int item) {
    sithInventory_g_aTypes[item].flags|=SITHINVENTORY_TYPE_REGISTERED;
    jkPlayer_playerInfos[0].aItems[item].amount=100;
    jkPlayer_playerInfos[0].aItems[item].state|=SITHINVENTORY_ITEM_AVAILABLE;
}
static void prepare(void) {
    bot.world=sithWorld_g_pCurrentWorld=&world;
    world.numThingsLoaded=5;
    world.numThings=4;
    world.numSectors=3;
    world.aSectors=sectors;
    world.aThings=things;
    for(int i=0;i<3;i++) sectors[i].id=i;
    sithNet_isMulti=1;
    sithNet_MultiModeFlags=0;
    Main_bMotsCompat=1;
    jkPlayer_maxPlayers=2;
    bot.now=21;
    bot.elite=1;
    Bot_ClearTarget();
    for(int i=0;i<5;i++) {
        SithThing *t=&things[i];
        t->idx=i; t->signature=i+1200; t->guid=i+900;
        t->actorParams.health=t->actorParams.maxHealth=100;
        t->sector=&sectors[0];
        t->type=i<2 ? SITH_THING_PLAYER : SITH_THING_ACTOR;
        t->collide=1; t->collideSize=t->moveSize=.06f;
        t->controlType=SITH_CT_AI;
        if(i<2) {
            SithPlayer *p=&jkPlayer_playerInfos[i];
            p->flags=1;p->playerNetId=40+i;p->pLocalPlayer=t;
            t->actorParams.pPlayer=p;
            Bot_Peer(i);
        } else t->flags=SITH_TF_DISABLED;
    }
    sithPlayer_g_pLocalPlayerThing=&things[0];
    sithPlayer_g_pLocalPlayer=&jkPlayer_playerInfos[0];
    grant(JKBM_STRIFLE);grant(JKBM_ENERGY);
}
#ifndef BASELINE
/* In MotS guns, do not turn a respawn into a long saber lunge. */
static void check_mots_draw(SithThing *self,SithThing *peer,SithThing *actor)
{
    static unsigned char before[sizeof(bot)], weapons[sizeof(mots)];
    memcpy(before,&bot,sizeof(bot));
    memcpy(weapons,&mots,sizeof(mots));
    SithPlayer player=*self->actorParams.pPlayer;
    SithThing original=*peer;
    int pistolFlags=sithInventory_g_aTypes[JKBM_BRYAR].flags;
    int saberFlags=sithInventory_g_aTypes[JKBM_SABER].flags;
    self->actorParams.pPlayer->aItems[JKBM_STRIFLE].amount=0;
    grant(JKBM_BRYAR);
    grant(JKBM_SABER);
    self->actorParams.pPlayer->curWeaponID=JKBM_BRYAR;
    peer->position=(rdVector3){.56f,0,0};
    bot.targetSlot=1;
    bot.targetNetId=jkPlayer_playerInfos[1].playerNetId;
    bot.targetGuid=peer->guid;
    bot.targetSignature=peer->signature;
    CHECK(!Bot_MotsHasHeavierGun(self) && Bot_MotsHasWeapon(self,JKBM_BRYAR));

    const int hp[]={100,0,1,50,51};
    for (int i=0;i<5;i++) {
        peer->actorParams.health=hp[i];
        CHECK(Bot_CurrentTarget(self)==peer);
        bot.nextSelect=0;
        mots.wantWeapon=0;
        CHECK(Bot_MotsSelectWeapon(self,.56f)==JKBM_BRYAR);
        CHECK(!mots.wantWeapon);
    }
    peer->actorParams.health=0;
    peer->actorParams.flags|=SITH_AF_IMMOBILE;
    Bot_MotsSelectWeapon(self,.56f);
    CHECK(mots.wantWeapon==JKBM_SABER);
    peer->actorParams.flags&=~SITH_AF_IMMOBILE;
    bot.nextSelect=0;
    mots.wantWeapon=0;
    memset(bot.keys,0,sizeof(bot.keys));
    peer->position=(rdVector3){.455f,0,0};
    Bot_MotsSelectWeapon(self,.455f);
    CHECK(mots.wantWeapon==JKBM_SABER);

    /* A known wound on an actor retains its inclusive upper bound. */
    flex_t oldHp=actor->actorParams.health;
    actor->actorParams.health=50;
    CHECK(Bot_MotsFinishable(actor));
    actor->actorParams.health=50.01f;
    CHECK(!Bot_MotsFinishable(actor));
    actor->actorParams.health=0;
    CHECK(!Bot_MotsFinishable(actor));
    CHECK(!Bot_MotsFinishable(NULL));
    actor->actorParams.health=oldHp;
    *self->actorParams.pPlayer=player;
    *peer=original;
    sithInventory_g_aTypes[JKBM_BRYAR].flags=pistolFlags;
    sithInventory_g_aTypes[JKBM_SABER].flags=saberFlags;
    memcpy(&bot,before,sizeof(bot));
    memcpy(&mots,weapons,sizeof(mots));
    fprintf(stderr,"MotS after a respawn: held the pistol, kept close and immobile draws\n");
}
#endif


__attribute__((constructor)) static void run_tests(void)
{
    prepare();
    SithThing *self=&things[0],*peer=&things[1],*actor=&things[4];
#ifndef BASELINE
    check_mots_draw(self,peer,actor);
#endif
    peer->position=(rdVector3){2,0,0};
    CHECK(Bot_ThingCount()==5);
    CHECK(Bot_MotsHasHeavierGun(self));
    CHECK(Bot_EnemyBase(self,1));
    bot.fairPerception=0;
    Bot_UpdateObjective(self);
    CHECK(nav.objective==BOT_OBJECTIVE_INTERCEPT && nav.objectiveThing==1);
    peer->actorParams.health=0;
    CHECK(Bot_PeerHealth(peer)==100);
    Bot_UpdateObjective(self);
    fprintf(stderr,"Intercept at stale zero HP: %d\n",nav.objective==BOT_OBJECTIVE_INTERCEPT);
#ifdef BASELINE
    CHECK(nav.objective!=BOT_OBJECTIVE_INTERCEPT);
#else
    CHECK(nav.objective==BOT_OBJECTIVE_INTERCEPT);
    CHECK(!Bot_KnownWound(peer,70));
    CHECK(Bot_InterceptStillValid(self));
#endif
    sithNet_MultiModeFlags=MULTIMODEFLAG_TEAMS;
    self->actorParams.pPlayer->teamNum=1;
    peer->actorParams.pPlayer->teamNum=2;
    actor->flags=0; actor->userval=1;
    actor->position=(rdVector3){1,.01f,0};
    CHECK(!Bot_EnemyActorBase(self,actor));
#ifndef BASELINE
    botProtected.count=-1;
#endif
    int blocked=Bot_ProtectedNear(self,actor->position,.25f);
    fprintf(stderr,"Ally in blast protected: %d\n",blocked);
#ifdef BASELINE
    CHECK(!blocked);
#else
    CHECK(blocked);
#endif
    /* No game data, a room with no surfaces. Include active player slots
       and an actor at the final allocated index. */
    Main_bMotsCompat=0;
    peer->actorParams.health=100;
    actor->position=(rdVector3){1,.38f,0};
    actor->physicsParams.vel=(rdVector3){0,-1.46f,0};
    int line=Bot_SafeLine(self,peer,peer->position,0.01f,.02f);
    actor->position=(rdVector3){1.95f,.20f,0};
    actor->physicsParams.vel=(rdVector3){0};
    int splash=Bot_SplashPointSafe(self,peer->position,.50f,.025f,.2f,.015f);
    fprintf(stderr,"Moving ally shot allowed %d, blast allowed %d\n",line,splash);
#ifdef BASELINE
    CHECK(line && splash);
#else
    CHECK(!line && !splash);
    CHECK(Bot_ProtectedVictim(self,actor));
    CHECK(!Bot_ProtectedVictim(self,peer));
    CHECK(!Bot_ProtectedVictim(self,NULL));
    CHECK(Bot_ProtectedCount(self)==1);
#endif
    actor->position=(rdVector3){1,1.3f,0};
    CHECK(Bot_SafeLine(self,peer,peer->position,.01f,.02f));
    CHECK(Bot_SplashPointSafe(self,peer->position,.50f,.025f,.2f,.015f));
#ifndef BASELINE
    actor->position=(rdVector3){1,.04f,0};
    actor->userval=2;
    botProtected.count=-1;
    CHECK(Bot_ProtectedCount(self)==0 && Bot_EnemyActorBase(self,actor));
    CHECK(Bot_SafeLine(self,peer,peer->position,.01f,.02f));
    actor->userval=1;
    actor->flags=SITH_TF_DEAD;
    botProtected.count=-1;
    CHECK(!Bot_ProtectedCount(self));
    actor->flags=0;
    sithNet_MultiModeFlags=0;
    CHECK(!Bot_ProtectedActor(self,actor));
    sithNet_MultiModeFlags=MULTIMODEFLAG_TEAMS;
    actor->userval=0;
    static rdModel3 model;
    strcpy(model.filename,"RED-4.3do");
    actor->renderData.type=RD_THING_MODEL3;
    actor->renderData.model3=&model;
    CHECK(Bot_ProtectedActor(self,actor));
    strcpy(model.filename,"yel-2.3do");
    CHECK(!Bot_ProtectedActor(self,actor));
    CHECK(Bot_EnemyActorBase(self,actor));
    actor->userval=1;
    CHECK(Bot_ProtectedActor(self,actor)); /* numeric side wins */
    actor->renderData.type=0;
    actor->flags=SITH_TF_DISABLED;
    botProtected.count=-1;
    peer->actorParams.pPlayer->teamNum=1;
    CHECK(Bot_ProtectedCount(self)==1 && Bot_ProtectedVictim(self,peer));
    CHECK(Bot_ProtectedNear(self,peer->position,.11f));
    peer->actorParams.pPlayer->teamNum=2;
    actor->userval=0;
    Main_bMotsCompat=1;
    sithNet_MultiModeFlags=0;
#endif
#ifndef BASELINE
    /* Check an incomplete remote health update on the second life. */
    peer->actorParams.health=0;
    peer->actorParams.maxHealth=30;
    CHECK(Bot_PeerHealth(peer)>0 && !Bot_KnownWound(peer,55));
    bot.fairPerception=1;
    Bot_ForgetPeerSight(1);
    Bot_UpdateObjective(self);
    CHECK(nav.objective==BOT_OBJECTIVE_NONE);
    Bot_NoteEnemySeen(1,peer->position,1);
    peer->position.x=9;
    peer->sector=&sectors[1];
    sectors[1].flags=SITH_SECTOR_UNDERWATER;
    Bot_UpdateObjective(self);
    CHECK(nav.objective==BOT_OBJECTIVE_INTERCEPT && nav.objectiveThing==1);
    CHECK(nav.objectivePos.x==2 && nav.objectiveSector==&sectors[0]);
    CHECK(Bot_InterceptStillValid(self));
    ++peer->actorParams.pPlayer->playerNetId;
    CHECK(!Bot_InterceptStillValid(self));
    bot.goal=1;bot.routeCount=4;
    Bot_CheckPursuit(self);
    CHECK(nav.objective==BOT_OBJECTIVE_NONE && bot.goal==-1 && bot.routeCount==0);
    CHECK(Bot_Peer(1) && !Bot_HasPeerSight(1,10));
    peer->sector=&sectors[0];peer->position.x=2;
    Bot_NoteEnemySeen(1,peer->position,1); ++peer->signature;
    CHECK(Bot_Peer(1) && !Bot_HasPeerSight(1,10));
    Bot_NoteEnemySeen(1,peer->position,1); ++peer->guid;
    CHECK(Bot_Peer(1) && !Bot_HasPeerSight(1,10));
    Bot_NoteEnemySeen(1,peer->position,1);
    peer->flags=SITH_TF_DEAD;
    CHECK(!Bot_PeerHealth(peer));
    Bot_ObservePeers(self);
    CHECK(!Bot_HasPeerSight(1,10));
    peer->flags=0;
    CHECK(Bot_Peer(1));
    CHECK(!Bot_HasPeerSight(1,10));
    Bot_NoteEnemySeen(1,peer->position,1);
    bot.now+=10.0f;
    CHECK(!Bot_HasPeerSight(1,10));
    Bot_UpdateObjective(self);
    CHECK(nav.objective==BOT_OBJECTIVE_NONE);
    Bot_NoteEnemySeen(1,peer->position,1);
    peer->actorParams.pPlayer->flags=0;
    CHECK(!Bot_Peer(1) && !Bot_HasPeerSight(1,10));
    /* Actor independent of our selected target. Walk behind a corner. */
    actor->position=(rdVector3){3,0,0};
    actor->flags=0;actor->actorParams.health=40;
    CHECK(Bot_KnownWound(actor,55) && !Bot_KnownWound(actor,30));
    bot.targetActorIdx=4;
    Bot_RecordActorSight(actor);
    Bot_ClearTarget();
    CHECK(!Bot_HasTarget() && Bot_HasActorSight(actor,6));
    actor->position.x=12;
    actor->sector=&sectors[1];
    bot.now+=2.5f;
    Bot_UpdateObjective(self);
    CHECK(nav.objective==BOT_OBJECTIVE_INTERCEPT && nav.objectiveThing==4);
    CHECK(nav.objectivePos.x==3 && nav.objectiveSector==&sectors[0]);
    CHECK(Bot_InterceptStillValid(self));
    actor->flags=SITH_TF_DEAD;
    CHECK(!Bot_InterceptStillValid(self) && !Bot_HasActorSight(actor,6));
    Bot_CheckPursuit(self);
    CHECK(!nav.objectiveValid && nav.objective==BOT_OBJECTIVE_NONE);
    actor->flags=0;
    ++actor->signature;
    CHECK(!Bot_HasActorSight(actor,6));
    --actor->signature; ++actor->guid;
    CHECK(!Bot_HasActorSight(actor,6));
    --actor->guid;
    int pslot=-1;
    SithThing *chosen=NULL;
    bot.nNodes=3;
    bot.nodes[1].sector=&sectors[0];bot.nodes[1].pos.x=3;
    bot.nodes[2].sector=&sectors[1];bot.nodes[2].pos.x=12;
    flex_t costs[]={0,10,1};
    int pick=Bot_ElitePursuit(self,0,costs,&pslot,&chosen);
    CHECK(pick==1 && chosen==actor && pslot==-1);
    nav.pursuitActor=5;nav.pursuitActorGuid=actor->guid;nav.pursuitActorSignature=actor->signature;
    Bot_CheckPursuit(self);
    CHECK(nav.pursuitActor==5);
    bot.now+=3.5f;
    Bot_CheckPursuit(self);
    CHECK(!nav.pursuitActor && !Bot_HasActorSight(actor,6));
    CHECK(Bot_ElitePursuit(self,0,costs,&pslot,&chosen)<0);
    CHECK(Bot_HasActorSight(actor,10));
    bot.now+=4.0f;
    Bot_UpdateObjective(self);
    CHECK(!Bot_HasActorSight(actor,10) && nav.objective==BOT_OBJECTIVE_NONE);
    CHECK(!Bot_HasActorSight(NULL,6) && !Bot_HasPeerSight(-1,6) && !Bot_HasPeerSight(JKPLAYER_NUM_INFOS,6));
#endif
#ifndef BASELINE
    /* The service controller is opt-in by geometry, mode and rules. */
    bot.fairPerception=0;
    Main_bMotsCompat=0;
    nav.ctf=1;
    bot.forceEnabled=0;
    c3Access.dry=0;
    CHECK(!C3_Enabled());
    c3Access.dry=1;
    CHECK(C3_Enabled());
    bot.forceEnabled=1;CHECK(!C3_Enabled());bot.forceEnabled=0;
    Main_bMotsCompat=1;CHECK(!C3_Enabled());Main_bMotsCompat=0;
    nav.ctf=0;CHECK(!C3_Enabled());nav.ctf=1;
    mano.version=3;CHECK(!C3_Enabled());mano.version=0;
    companion.policy.mode=CP_RESOURCE;CHECK(!C3_Enabled());companion.policy.mode=0;
    CHECK(C3_Enabled());
    /* Both bots approach the same deck. Board one at a time. */
    peer->actorParams.pPlayer->teamNum=1;
    peer->actorParams.pPlayer->flags=1;
    peer->sector=self->sector=&sectors[0];
    sectors[0].id=700;
    sectors[1].id=790;
    nav.flag[0]=2;nav.flag[1]=3;
    things[2].flags=things[3].flags=0;
    things[2].type=things[3].type=SITH_THING_ITEM;
    peer->position=self->position=(rdVector3){-5.618f,-1.055f,-1.281f};
#define YIELDS(t) C3_YieldLift(t,790,-5.614f,-.83f,-1.281f)
    CHECK(YIELDS(peer) && !YIELDS(self));
    things[3].attach_flags=SITH_ATTACH_THING;
    things[3].attachedThing=peer;
    CHECK(YIELDS(self) && !YIELDS(peer));
    self->sector=&sectors[1];
    CHECK(!YIELDS(self) && YIELDS(peer));
    peer->sector=&sectors[1];
    CHECK(YIELDS(self) && !YIELDS(peer));
    peer->flags=SITH_TF_DEAD;
    CHECK(!YIELDS(self));
    peer->flags=0;
    peer->position.z=2.38f;
    CHECK(!YIELDS(self));
    peer->position.z=-1.28f;
    peer->actorParams.pPlayer->teamNum=2;
    CHECK(!YIELDS(self));
#undef YIELDS
#endif
#ifndef BASELINE
    /* A route recovered on the wrong side of a colored door may have no key. */
    CHECK(!C3_TeamTraffic(self));
    CHECK(!C3_DirectReturn(self,2));
    self->sector=&sectors[0]; self->sector->id=605;
    C3_Locate(self,2);
    CHECK(c3.stage==C3_GOLD_EXIT && c3.step==2);
    C3_Start(C3_TO_RED,0);
    CHECK(C3_Next(self,1)==C3_RED_FREIGHT);
    /* A floor event is lost if the lift is moving. Only call a stationary
       car from its own plate. A raised ring can bypass the exit key. */
    unsigned char savedRoute[sizeof c3];
    memcpy(savedRoute,&c3,sizeof c3);
    int oldAttach=self->attach_flags;
    world.numThingsLoaded=35;
    world.numThings=34;
    world.numSectors=794;
    /* A centered guest can make one landing attempt. A host, bystander,
       moving platform, off-center rider or wrong car never requests a hop. */
    {
        int server=sithNet_isServer;
        rdVector3 savedPos=self->position, savedVel=self->physicsParams.vel;
        SithThing *savedCar=self->attachedThing;
        for (int side=1;side<=2;side++) {
            int carIdx=side==1?29:30,sec=side==1?790:793;
            SithThing *car=&things[carIdx];
            int lift=side==1?C3_RED_LIFT:C3_GOLD_LIFT;
            car->idx=carIdx;car->type=SITH_THING_COG;car->curframe=0;
            car->position=side==1?(rdVector3){-5.614f,-.831f,-1.431f}:(rdVector3){2.15f,.65f,-1.356f};
            self->sector=&sectors[sec];self->sector->id=sec;
            self->position=car->position;self->position.z+=.15f;
            self->physicsParams.vel=(rdVector3){0};
            self->attachedThing=car;self->attach_flags=SITH_ATTACH_THINGFACE;
            c3.reboard=0;c3.stepOffUntil=0;
            sithNet_isServer=0;
            CHECK(C3_DeckTap(self,lift,side,1.01f));
            CHECK(!C3_DeckTap(self,lift,side,.9f));
            CHECK(!C3_DeckTap(self,lift,side-1,1.1f));
            CHECK(!C3_DeckTap(self,C3_GOLD_LOOK,side,1.1f));
            sithNet_isServer=1;CHECK(!C3_DeckTap(self,lift,side,1.1f));sithNet_isServer=0;
            sithNet_isMulti=0;CHECK(!C3_DeckTap(self,lift,side,1.1f));sithNet_isMulti=1;
            self->attach_flags=SITH_ATTACH_SURFACE;CHECK(!C3_DeckTap(self,lift,side,1.1f));
            self->attach_flags=SITH_ATTACH_THINGFACE;
            self->attachedThing=&things[4];CHECK(!C3_DeckTap(self,lift,side,1.1f));self->attachedThing=car;
            car->trackParams.flags=5;CHECK(!C3_DeckTap(self,lift,side,1.1f));car->trackParams.flags=0;
            car->curframe=1;CHECK(!C3_DeckTap(self,lift,side,1.1f));car->curframe=0;
            self->position.x+=.08f;CHECK(!C3_DeckTap(self,lift,side,1.1f));self->position.x=car->position.x;
            self->position.y+=.08f;CHECK(!C3_DeckTap(self,lift,side,1.1f));self->position.y=car->position.y;
            self->physicsParams.vel.y=.3f;CHECK(!C3_DeckTap(self,lift,side,1.1f));self->physicsParams.vel.y=0;
            CHECK(C3_DeckTap(self,lift,side,1.1f));
            c3.reboard=1;CHECK(!C3_DeckTap(self,lift,side,1.1f));c3.reboard=0;
            memset(car,0,sizeof(*car));
        }
        sithNet_isServer=server;
        self->position=savedPos;self->physicsParams.vel=savedVel;self->attachedThing=savedCar;
        memcpy(&c3,savedRoute,sizeof c3);
    }
    for (int side=1; side<=2; ++side) {
        int leg=side==1 ? C3_RED_LOOK : C3_GOLD_LOOK;
        int plate=side==1 ? 529 : 517;
        int carId=side==1 ? 34 : 32;
        int fetch=side==1 ? C3_RED_FETCH : C3_GOLD_FETCH;
        int hop=side==1 ? C3_RED_HOP : C3_GOLD_HOP;
        SithThing *car=&things[carId];
        self->sector=&sectors[plate];
        self->sector->id=plate;
        self->attach_flags=SITH_ATTACH_SURFACE;
        car->idx=carId;
        car->type=SITH_THING_COG;
        car->position.z=side==1 ? -1.431f : -1.356f;
        CHECK(C3_RecallOverlook(self,leg,2,4.1f));
        CHECK(!C3_RecallOverlook(self,leg,2,4.0f));
        CHECK(!C3_RecallOverlook(self,leg,1,5.0f));
        CHECK(!C3_RecallOverlook(self,side==1 ? C3_GOLD_LOOK : C3_RED_LOOK,2,5.0f));
        car->trackParams.flags=1;
        CHECK(!C3_RecallOverlook(self,leg,2,5.0f));
        car->trackParams.flags=0;
        self->attach_flags=0;
        CHECK(!C3_RecallOverlook(self,leg,2,5.0f));
        self->attach_flags=SITH_ATTACH_SURFACE;
        car->curframe=1;
        CHECK(!C3_RecallOverlook(self,leg,2,5.0f));
        car->curframe=0;
        car->position.z=side==1 ? -.481f : 2.144f;
        CHECK(!C3_RecallOverlook(self,leg,2,5.0f));
        C3_Start(leg,2);
        c3.team=3-side;
        CHECK(C3_Next(self,side)==fetch);
        C3_Start(fetch,0);
        CHECK(C3_Next(self,side)==(side==1 ? C3_RED_KEY : C3_GOLD_KEY));
        C3_Start(leg,2);
        c3.team=side;
        CHECK(C3_Next(self,side)==hop);
    }
    self->sector=&sectors[0];
    self->attach_flags=oldAttach;
    world.numThingsLoaded=5;
    world.numThings=4;
    world.numSectors=3;
    grant(83);grant(84);
    for (int side=1; side<=2; ++side) {
        C3_Start(side==1 ? C3_RED_LOOK : C3_GOLD_LOOK,2);
        c3.team=3-side;
        CHECK(C3_Next(self,side)==(side==1 ? C3_RED_HOP : C3_GOLD_HOP));
    }
    memcpy(&c3,savedRoute,sizeof c3);
    CHECK(C3_DirectReturn(self,1) && C3_DirectReturn(self,2));
    CHECK(C3_Next(self,1)==C3_DOWN_RED);
    C3_Locate(self,2);
    CHECK(c3.stage==C3_DOWN_GOLD && c3.step==3);
    peer->actorParams.pPlayer->teamNum=self->actorParams.pPlayer->teamNum;
    CHECK(C3_TeamTraffic(self) && !C3_DirectReturn(self,1) && !C3_DirectReturn(self,2));
    C3_Locate(self,2);
    CHECK(c3.stage==C3_GOLD_EXIT && c3.step==2);
    C3_Start(C3_TO_RED,0);
    CHECK(C3_Next(self,1)==C3_RED_FREIGHT);
    peer->actorParams.pPlayer->flags=0;
    CHECK(!C3_TeamTraffic(self));
    /* Replay the last ring waypoint on both bases. Defenders can
       finish their route. An actual carrier still needs to cross. */
    world.numSectors=794;
    bot.graphDone=1;
    nav.ctf=1;
    for (int side=1;side<=2;side++) {
        int leg=side==1 ? C3_RED_RING : C3_GOLD_RING;
        int hop=side==1 ? C3_RED_HOP : C3_GOLD_HOP;
        int clear=side==1 ? C3_RED_CLEAR : C3_GOLD_CLEAR;
        int idx=side==1 ? 455 : 439;
        self->actorParams.pPlayer->teamNum=side;
        self->sector=&sectors[idx];self->sector->id=idx;
        self->position=side==1 ? (rdVector3){-4.840f,-2.771f,-1.281f} :
                                (rdVector3){1.756f,-.052f,-1.206f};
        c3.team=side;c3.life=red.life;
        things[2].attach_flags=things[3].attach_flags=0;
        things[2].attachedThing=things[3].attachedThing=NULL;
        nav.objective=BOT_OBJECTIVE_DEFEND;
        C3_Start(leg,4);
        C3_Route(self,0);
        fprintf(stderr,"Defender %d at post: %d\n",side,c3.stage==C3_NONE);
        CHECK(c3.stage==C3_NONE);
        C3_Start(clear,0);
        C3_Route(self,0);
        CHECK(c3.stage==C3_NONE);
        nav.objective=BOT_OBJECTIVE_ESCORT;
        C3_Start(C3_HOLD,0);
        C3_Route(self,0);
        CHECK(c3.stage==C3_NONE);
        SithThing *carried=&things[side==1 ? 3 : 2];
        carried->attach_flags=SITH_ATTACH_THING;
        carried->attachedThing=self;
        CHECK(Bot_ObjectiveCarrier(self));
        nav.objective=BOT_OBJECTIVE_RETURN;
        C3_Start(leg,4);
        C3_Route(self,0);
        CHECK(c3.stage==hop);
        nav.objective=BOT_OBJECTIVE_DEFEND; /* Stale objective, carrier wins. */
        C3_Start(leg,4);
        C3_Route(self,0);
        CHECK(c3.stage==hop);
    }
    /* A carrier standing on the gold elevator skipped the last dry
       approach mark. It should leave immediately at the upper landing. */
    self->actorParams.pPlayer->teamNum=c3.team=1;
    self->sector=&sectors[793];self->sector->id=793;
    self->position=(rdVector3){2.185f,.646f,2.069f};
    things[2].attach_flags=0;
    things[3].attach_flags=SITH_ATTACH_THING;
    things[3].attachedThing=self;
    nav.objective=BOT_OBJECTIVE_RETURN;
    C3_Start(C3_GOLD_CLEAR,2);
    C3_Route(self,0);
    CHECK(c3.stage==C3_GOLD_EXIT);
    for(int side=1;side<=2;side++){
        for(int s=0;s<794;s++){
            self->sector->id=s;C3_Start(C3_NONE,0);C3_Locate(self,side);
            if(c3.stage && (c3.step<0 || c3.step>=c3Legs[c3.stage].count)){
                fprintf(stderr,"invalid route start %d %d\n",s,side);_Exit(72);
            }
        }
    }

    /* Use the same resolved map identity as Transfer_Context. No game
       files or stubbed actions needed for these scope and route checks. */
    const char *castle="d93af189ec8b02e5939fb28f698e447cfa59f58aa6cea99dbb70da6228581b36";
    const char *acro="4dde62f6434224fb41814b463a0f4d844dbfdcdc14af87700cb960b2dd44736a";
    nav.ctf=0;nav.ktfy=0;nav.objective=BOT_OBJECTIVE_NONE;
    Main_bMotsCompat=0;bot.forceEnabled=0;bot.sabersOnly=0;mano.version=0;
    sithNet_MultiModeFlags=0x90;
    strcpy(world.map_jkl_fname,"tskcs.jkl");
    world.numSectors=104;world.numSurfaces=937;
    self->sector=&sectors[0];self->sector->id=1;
    CustomMaps_Init(castle);CHECK(customMaps.kind==MAP_CASTLE);
    CM_Set(TK_CROWN,1,-1);
    CustomMaps_Init(acro);CHECK(!customMaps.kind && !customMaps.path);
    CustomMaps_Init(NULL);CHECK(!customMaps.kind);
    CustomMaps_Init("");CHECK(!customMaps.kind);
    char modified[65];strcpy(modified,castle);modified[63]='0';
    CustomMaps_Init(modified);CHECK(!customMaps.kind);
    --world.numSectors;CustomMaps_Init(castle);CHECK(!customMaps.kind);++world.numSectors;
    --world.numSurfaces;CustomMaps_Init(castle);CHECK(!customMaps.kind);++world.numSurfaces;
    strcpy(world.map_jkl_fname,"other.jkl");CustomMaps_Init(castle);CHECK(!customMaps.kind);
    strcpy(world.map_jkl_fname,"tskcs.jkl");
    Main_bMotsCompat=1;CustomMaps_Init(castle);CHECK(!customMaps.kind);Main_bMotsCompat=0;
    CustomMaps_Init(castle);
    bot.now=33;red.life=2;
    bot.axes[INPUT_FUNC_SLIDE]=.125f;
    bot.keys[INPUT_FUNC_ACTIVATE]=0;
#define TEST_DISALLOWED(condition,off) do { \
        condition; customMaps.life=2; CustomMaps_Step(self,NULL); \
        CHECK(customMaps.life==-1 && bot.axes[INPUT_FUNC_SLIDE]==.125f && !bot.keys[INPUT_FUNC_ACTIVATE]); \
        off; \
    } while(0)
    TEST_DISALLOWED(bot.forceEnabled=1,bot.forceEnabled=0);
    TEST_DISALLOWED(bot.sabersOnly=1,bot.sabersOnly=0);
    TEST_DISALLOWED(Main_bMotsCompat=1,Main_bMotsCompat=0);
    TEST_DISALLOWED(nav.ctf=1,nav.ctf=0);
    TEST_DISALLOWED(nav.ktfy=1,nav.ktfy=0);
    TEST_DISALLOWED(sithNet_MultiModeFlags=MULTIMODEFLAG_COOP,sithNet_MultiModeFlags=0x80);
    TEST_DISALLOWED(sithNet_MultiModeFlags=MULTIMODEFLAG_TEAMS,sithNet_MultiModeFlags=0x80);
    TEST_DISALLOWED(mano.version=2,mano.version=0);
    TEST_DISALLOWED(companion.policy.mode=CP_RESOURCE,companion.policy.mode=0);
#undef TEST_DISALLOWED
    CustomMaps_Step(NULL,peer);CHECK(customMaps.life==-1);
    self->position=(rdVector3){4.15f,-1.65f,.319f};
    self->sector->id=103;
    bot.rawTurn=.27f;bot.rawPitch=-.13f;
    CustomMaps_Step(self,peer);
    CHECK(customMaps.life==red.life && customMaps.path==TK_STOCK);
    CHECK(bot.rawTurn==.27f && bot.rawPitch==-.13f);
    CHECK(!bot.keys[INPUT_FUNC_ACTIVATE]);
    customMaps.turns=1;
    CustomMaps_Step(self,peer);CHECK(!customMaps.turns);
    self->sector->id=99;
    CustomMaps_Step(self,peer);CHECK(customMaps.path==TK_UNDER && customMaps.step==3);
    self->sector->id=0;
    self->position=(rdVector3){0,.62f,.119f};
    CustomMaps_Step(self,peer);CHECK(customMaps.path==CM_NONE && customMaps.retry>bot.now);
    self->sector->id=52;CustomMaps_Step(self,peer);CHECK(customMaps.path==TK_NORTH && customMaps.turns==1);
    self->sector->id=55;CustomMaps_Step(self,peer);CHECK(customMaps.path==TK_WEST);
    self->position.z=5.484f;
    self->sector->id=71;CustomMaps_Step(self,peer);CHECK(customMaps.path==TK_CROWN);
    self->sector->id=1;
    red.life++;CustomMaps_Step(self,peer);CHECK(customMaps.life==red.life && !customMaps.path);
    CM_Set(TK_WEST,-1,1);
    bot.now-=4;CustomMaps_Step(self,peer);CHECK(!customMaps.path);
    self->sector->id=11;self->position=(rdVector3){2.0f,0,.45f};
    self->physicsParams.vel=(rdVector3){0,0,-1.02f};
    CustomMaps_Step(self,peer);CHECK(customMaps.padExit>bot.now+1);
    bot.now+=.45f;self->physicsParams.vel.z=1.64f;
    CustomMaps_Step(self,peer);CHECK(customMaps.padExit>bot.now && !bot.keys[INPUT_FUNC_JUMP]);
    self->sector->id=17;self->position.z=1.06f;self->physicsParams.vel.z=2.35f;
    CM_Set(TK_FROM_LOW,1,-1);
    CustomMaps_Step(self,peer);CHECK(customMaps.step==3);
    self->physicsParams.vel=(rdVector3){0,0,0};
    self->sector->id=1;
    /* A new map must never inherit progress through a passage. */
    CM_Set(TK_RISE,-1,1);
    strcpy(world.map_jkl_fname,"acrophobia.jkl");world.numSectors=140;world.numSurfaces=1962;
    CustomMaps_Init(castle);CHECK(!customMaps.kind && !customMaps.path);
    CustomMaps_Init(acro);CHECK(customMaps.kind==MAP_ACRO);
    self->sector->id=3;
    self->position=(rdVector3){0,-.2f,1.319f};
    CustomMaps_Step(self,peer);CHECK(customMaps.path==AC_SHELF);
    CHECK(bot.rawTurn==.27f && bot.rawPitch==-.13f);
    bot.now+=5;CustomMaps_Step(self,peer);CHECK(!customMaps.path && customMaps.retry>bot.now);
    self->sector->id=19;self->position=(rdVector3){-3.49f,-.2f,.119f};
    red.life++;CustomMaps_Step(self,NULL);CHECK(customMaps.path==AC_END);
    self->sector->id=97;self->position=(rdVector3){-2.62f,.36f,.119f};
    CM_Set(AC_WING,-1,1);customMaps.step=2;
    bot.rawTurn=.27f;bot.rawPitch=-.13f;
    CustomMaps_Step(self,peer);CHECK(customMaps.path==AC_WING && customMaps.step==2);
    CHECK(bot.rawTurn==.27f && bot.rawPitch==-.13f);
    /* On Acrophobia, waiting on the lip avoids walking under another
       player's car. A passenger riding that same car stays on it. */
    self->sector->id=105;
    self->position=(rdVector3){-.014f,-.18f,.119f};
    self->attach_flags=0;self->attachedThing=NULL;
    things[2].flags=0;things[2].type=SITH_THING_ACTOR;
    things[2].moveType=SITH_MT_PATH;
    things[2].position=(rdVector3){0,0,1.1875f};
    CHECK(CM_LiftEdge(self,1,105) && customMaps.path==AC_MID);
    CHECK(!bot.keys[INPUT_FUNC_JUMP] && !bot.keys[INPUT_FUNC_ACTIVATE]);
    things[2].position.z=-.0125f;CHECK(!CM_LiftEdge(self,1,105));
    self->sector->id=138;
    things[2].position.z=.028f;
    self->attach_flags=SITH_ATTACH_THING;self->attachedThing=&things[2];
    CHECK(!CM_LiftEdge(self,1,138));
    self->attach_flags=0;self->attachedThing=NULL;
    self->position=(rdVector3){1.617f,.138f,.119f};
    self->physicsParams.vel=(rdVector3){.45f,-.92f,0};
    CHECK(CM_Rail(self,95) && !bot.keys[INPUT_FUNC_JUMP]);
    CHECK(!CM_Rail(self,105));
    self->position.y=.25f;self->physicsParams.vel.y=.01f;
    CHECK(!CM_Rail(self,95));
    CustomMaps_Init("");CHECK(!customMaps.kind && !customMaps.path && !customMaps.retry);

    fprintf(stderr,"checked 1588 route entries\n");
#endif
    fprintf(stderr,"PASS %d tests\n",tests);_Exit(0);
}
