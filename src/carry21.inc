/* One lock-protected local track. IDs are call ordinals, NOT subject IDs.
   Use adjacent, timely observations with matched face motion, then current pixels.
   A propagated point never refreshes its own template or submits directly. */
typedef struct {
    u32 entry, at, anchor;
    u16 x,y,cx,cy,h,seen;
    u8 patch[49], spare[3];
} Carry;
_Static_assert(sizeof(Carry)==76,"state");
#define IN_RETRY __attribute__((section(".carry_helper"),noinline))
static IN_RETRY int crop21(const u8 *p,int x,int y,int h,u8 *dst){
    int d=(h+16)/32,total=0;
    for(int j=-3;j<=3;j++)for(int i=-3;i<=3;i++){
        int u=x+i*d,v=p[(y+j*d)*1280+2*(u&~1)+(u&1)];
        *dst++=v;total+=v;
    }
    return (total+24)/49;
}
static IN_RETRY int inside21(const Observation *f,int x,int y){
    int h=f->h;
    return 3*ab(x-f->cx)<=h && y<f->cy && 3*(f->cy-y)<=h;
}
static NOINLINE int predict21(Carry *s,const u8 *p,const Observation *f,Suggestion *a,int x,int y){
    u8 buf[49];
    int mean=0,energy=0,d=(f->h+32)/64;
    for(int k=0;k<49;k++)mean+=s->patch[k];
    mean=(mean+24)/49;
    for(int k=0;k<49;k++)energy+=ab(s->patch[k]-mean);
    if(energy<392)return 0;
    int best=99999,bx=0,by=0,err=99999;
    for(int i=-4;i<=4;i++)for(int j=-4;j<=4;j++){
        int u=x+i*d,v=y+j*d;
        if(!inside21(f,u,v))continue;
        int delta=crop21(p,u,v,f->h,buf)-mean,e=0;
        for(int k=0;k<49;k++)e+=ab(buf[k]-s->patch[k]-delta);
        int cost=e+4*(i*i+j*j);
        if(cost<best){best=cost;bx=u;by=v;err=e;}
    }
    if(err>49*17 || 100*err>58*energy)return 0;
    a->x=bx;a->y=by;
    return 1;
}
static NOINLINE int carry21(Carry *s,const u8 *p,const Observation *f,Suggestion *a,
                             u32 entry,u32 ended,u32 tick,int mask){
    int h=f->h,cx=f->cx,cy=f->cy;
    int continuous=s->seen && s->entry==ended && entry==ended+1u &&
        (tick-s->at-1u)<12 && tick-s->anchor<=20 &&
        ab(h-s->h)*4<=s->h && 9*(sq(cx-s->cx)+sq(cy-s->cy))<=sq(s->h);
    int x=cx+(continuous?s->x-s->cx:0),y=cy+(continuous?s->y-s->cy:-h/7);
    const u16 *raw=f->eye+(mask==2?2:0);
    int u=a->x?a->x:raw[0],v=a->x?a->y:raw[1];
    int valid=u && v && inside21(f,u,v);
    int near=valid && sq(x-u)+sq(y-v)<=sq((h+5)/10);
    int tr=0;
    if(continuous && !a->x && !near && s->seen==2 && predict21(s,p,f,a,x,y)){
        u=a->x;v=a->y;
        if(mask && sq(u-raw[0])+sq(v-raw[1])<=144){s->seen=0;return 0;}
        tr=1;
    }else if(valid){
        s->seen=continuous && near?2:1;
        s->anchor=tick;
        crop21(p,u,v,h,s->patch);
    }else {s->seen=0;return 0;}
    s->entry=entry;s->at=tick;s->cx=cx;s->cy=cy;s->h=h;s->x=u;s->y=v;
    return tr;
}
