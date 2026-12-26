/* 中文模块说明：原厂36工作窗搜索后，仅对缺失眼执行一次原厂40窗35比例补搜。 */
/* 中文说明：从对应原厂应用取眼搜索初值和单眼搜索核。 */
#ifdef GFX100S_V25
#define EYE_SEEDS 0x025A3B44
#define EYE_SEARCH 0x025A771C
#else
#define EYE_SEEDS 0x025A3C68
#define EYE_SEARCH 0x025A7840
#endif

typedef unsigned short u16;
typedef unsigned char u8;
typedef unsigned int u32;
#include "d342_retry.h"

/* 方法说明：使用本次原始脸描述重新生成几何初值，已有眼点保留，沿用原厂滚转和单眼核。 */
void gfx_native_eye_missing_retry(const u8 *descriptor, const u8 *image, u32 width, u32 height,
                                  u16 *output, u32 original_status) {
    u32 entry=WORD(GFX_EYE_BEGIN);
    if (!original_status) {
        d342_report(entry,0,0,0);
        return;
    }
    u32 before=d342_slots(output);
    if (before==3) {
        d342_report(entry,1,before,before);
        return;
    }
    u16 seeds[4];
    ((int (*)(const void *, void *))EYE_SEEDS)(descriptor, seeds);
    u16 parameters[5] = {160, 40, 40, 40, 40};
    u32 radius = *(const u16 *)(descriptor + 12) * 35u / 100u;
    u32 roll = ((const u16 *)0x028ED7D0)[descriptor[0x13]];
    for (u32 eye = 0; eye < 2; ++eye) {
        if (output[eye * 2] || output[eye * 2 + 1]) continue;
        u16 point[2] = {seeds[eye * 2], seeds[eye * 2 + 1]};
        int found = ((int (*)(void *, const void *, u32, u32, u32, const void *, u32, u32))EYE_SEARCH)(
            point, image, width, height, radius, parameters, roll, 9 + eye);
        if (found && (point[0] || point[1])) {
            output[eye * 2] = point[0];
            output[eye * 2 + 1] = point[1];
        }
    }
    d342_report(entry,1,before,d342_slots(output));
}
