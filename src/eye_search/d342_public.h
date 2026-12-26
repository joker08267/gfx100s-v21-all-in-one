/* GPL-2.0-only. Imported from the verified v34 source configuration. */
typedef u32 af3_u32;
#define GFX_EYE_BEGIN 76609860u
#define GFX_EYE_END 76609864u
#define GFX_AF3_LOG_EMIT 8954256u
#define WORD(at) (*(volatile af3_u32 *)(at))
static void trace(af3_u32 event,af3_u32 a,af3_u32 b,af3_u32 c,af3_u32 d) {
    ((void (*)(af3_u32,af3_u32,af3_u32,af3_u32,af3_u32))GFX_AF3_LOG_EMIT)(event,a,b,c,d);
}
