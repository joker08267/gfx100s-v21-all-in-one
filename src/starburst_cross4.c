/*
 * GFX100S 2.13 In-Camera 102MP 4-Line Cross Screen Starburst Filter (Clarity -3)
 *
 * V2.1.1 Optical Realism Upgrade:
 *   - Removed temporary top-left diagnostic bar completely.
 *   - Upgraded from thin geometric hairline (max_hw=11 px) to realistic optical
 *     glass cross-screen diffraction profile:
 *       1) Soft radial core halo around each point light (radius ~0.55% of width,
 *          quadratic-squared falloff) so rays emerge organically from a glowing core.
 *       2) Dual-layer feathered 4-line (+/-45 deg) diffraction spikes:
 *            - Wide soft outer diffraction feather (max_hw ~ w_px/290 = 40 px half-width
 *              = 80 px full width at base on 102MP, t^2 cross-section)
 *            - Bright luminous inner optical spine (t^4 cross-section)
 *          with smooth cubic-like longitudinal taper to a fine gossamer tip.
 *       3) Y-only Screen blend on native Fujifilm XP4 packed YC422 ([Y0, Y1, Cb, Cr]),
 *          preserving each light source's natural color (warm lamps stay warm, LEDs stay crisp).
 *   - Safe 16 MB (0x01000000) aligned MMU supersection mapping via 0x02312DF8(0x15)
 *     + hardware D-cache clean/invalidate (0x012B92F0) before scan & after draw.
 */
#include <stdint.h>

typedef uint8_t  u8;
typedef int8_t   s8;
typedef uint16_t u16;
typedef int16_t  s16;
typedef uint32_t u32;
typedef int32_t  s32;
typedef uint64_t u64;

typedef int  (*fn_mmu_map_t)(u32 slot, u32 unused, u32 phys_lo, u32 phys_hi,
                             u32 map_size, u32 uncached, u32 *out_va, u32 *out_handle);
typedef int  (*fn_mmu_unmap_t)(u32 handle, u32 *va_ptr);
typedef void (*fn_dcache_flush_t)(void);

#define MMU_MAP_FN       ((fn_mmu_map_t)0x02312DF8U)
#define MMU_UNMAP_FN     ((fn_mmu_unmap_t)0x02313400U)
#define DCACHE_FLUSH_FN  ((fn_dcache_flush_t)0x012B92F0U)

#define CHUNK_SIZE    0x01000000U  /* 16 MB supersection (exact stock slot 0x15 size) */
#define CHUNK_MASK    0x00FFFFFFU
#define MAX_STARS     24U

typedef struct {
    s32 x;
    s32 y;
    s32 score;
    s32 contrast;
} StarPt;

/* Fujifilm XP4 packed YC422 ([Y0, Y1, Cb, Cr]): map pixel x -> Y byte offset */
static inline s32 y_off_px(s32 x) {
    return ((x & ~1) << 1) | (x & 1);
}

static inline void screen_blend_y(u8 *prow, s32 x, s32 alpha) {
    if (alpha <= 0) return;
    if (alpha > 255) alpha = 255;
    s32 boff = y_off_px(x);
    s32 old_y = (s32)prow[boff];
    prow[boff] = (u8)(old_y + (((255 - old_y) * alpha) >> 8));
}

static void add_star(StarPt *stars, u32 *n_stars, s32 x, s32 y, s32 score, s32 contrast, s32 min_dist2) {
    u32 n = *n_stars;
    for (u32 i = 0U; i < n; ++i) {
        s32 dx = x - stars[i].x;
        s32 dy = y - stars[i].y;
        if (dx * dx + dy * dy < min_dist2) {
            if (score > stars[i].score) {
                stars[i].x = x;
                stars[i].y = y;
                stars[i].score = score;
                stars[i].contrast = contrast;
            }
            return;
        }
    }
    if (n < MAX_STARS) {
        stars[n].x = x;
        stars[n].y = y;
        stars[n].score = score;
        stars[n].contrast = contrast;
        *n_stars = n + 1U;
    } else {
        u32 min_i = 0U;
        for (u32 i = 1U; i < MAX_STARS; ++i) {
            if (stars[i].score < stars[min_i].score) min_i = i;
        }
        if (score > stars[min_i].score) {
            stars[min_i].x = x;
            stars[min_i].y = y;
            stars[min_i].score = score;
            stars[min_i].contrast = contrast;
        }
    }
}

static void starburst_chunked_yc(u64 yc_phys64, s32 w_px, s32 h, s32 stride_bytes) {
    s32 step = (w_px / 480) & ~1;
    if (step < 2) step = 2;

    s32 ring_r = (w_px / 64) & ~1;
    if (ring_r < 12) ring_r = 12;
    if (ring_r > 180) ring_r = 180;
    s32 d45 = ((ring_r * 181) >> 8) & ~1;

    s32 min_dist = w_px / 28;
    if (min_dist < 20) min_dist = 20;
    s32 min_dist2 = min_dist * min_dist;

    const s32 rx[8] = { ring_r, -ring_r, 0, 0,  d45, -d45,  d45, -d45 };
    const s32 ry[8] = { 0, 0, ring_r, -ring_r,  d45,  d45, -d45, -d45 };

    StarPt stars[MAX_STARS];
    u32 n_stars = 0U;

    s32 margin_x = (ring_r + 4) & ~1;
    if (margin_x * 2 >= w_px || ring_r * 2 >= h) return;

    u64 total_bytes = (u64)(u32)stride_bytes * (u64)(u32)h;
    u64 end_phys64  = yc_phys64 + total_bytes;

    /* Invalidate/clean CPU D-cache BEFORE scanning so we read fresh DDR from HW Clarity DMA */
    DCACHE_FLUSH_FN();

    /* Pass 1: Sparse point-light detection in 16 MB supersections */
    for (u64 chunk_phys = yc_phys64 & ~(u64)CHUNK_MASK; chunk_phys < end_phys64; chunk_phys += CHUNK_SIZE) {
        u32 va = 0U, handle = 0U;
        if (MMU_MAP_FN(0x15U, 0U, (u32)chunk_phys, (u32)(chunk_phys >> 32), CHUNK_SIZE, 1U, &va, &handle) != 0) {
            continue;
        }
        if (va != 0U) {
            u64 c_start = (chunk_phys > yc_phys64) ? chunk_phys : yc_phys64;
            u64 c_end   = (chunk_phys + CHUNK_SIZE < end_phys64) ? (chunk_phys + CHUNK_SIZE) : end_phys64;

            u32 off0 = (u32)(c_start - yc_phys64);
            u32 off1 = (u32)(c_end - yc_phys64);
            s32 y0 = (s32)((off0 + (u32)stride_bytes - 1U) / (u32)stride_bytes);
            s32 y1 = (s32)(off1 / (u32)stride_bytes);

            s32 scan_y0 = y0 + ring_r + 1;
            s32 scan_y1 = y1 - ring_r - 1;
            if (scan_y0 < ring_r + 2) scan_y0 = ring_r + 2;
            if (scan_y1 > h - ring_r - 2) scan_y1 = h - ring_r - 2;

            s32 rem = scan_y0 % step;
            if (rem != 0) scan_y0 += (step - rem);

            for (s32 y = scan_y0; y < scan_y1; y += step) {
                const u8 *row = (const u8 *)(va + (u32)(yc_phys64 + (u64)(u32)y * (u64)(u32)stride_bytes - chunk_phys));
                for (s32 x = margin_x; x < w_px - margin_x; x += step) {
                    s32 v = (s32)row[x << 1];
                    if (v < 216) continue;

                    /* Refine peak center locally (+/- step/2) */
                    s32 bx = x, by = y, bv = v;
                    s32 half_s = (step >> 1) & ~1;
                    if (half_s >= 2) {
                        s32 sub_step = (half_s > 4) ? 4 : 2;
                        for (s32 dy = -half_s; dy <= half_s; dy += sub_step) {
                            const u8 *r2 = row + dy * stride_bytes;
                            for (s32 dx = -half_s; dx <= half_s; dx += sub_step) {
                                s32 tv = (s32)r2[(x + dx) << 1];
                                if (tv > bv) { bv = tv; bx = x + dx; by = y + dy; }
                            }
                        }
                    }

                    /* Relative-contrast 8-point ring check (rejects white skies/walls) */
                    s32 dark_cnt = 0;
                    s32 ring_sum = 0;
                    s32 thresh = bv - 24;
                    const u8 *brow = (const u8 *)(va + (u32)(yc_phys64 + (u64)(u32)by * (u64)(u32)stride_bytes - chunk_phys));
                    for (u32 k = 0U; k < 8U; ++k) {
                        s32 rv = (s32)brow[ry[k] * stride_bytes + ((bx + rx[k]) << 1)];
                        ring_sum += rv;
                        if (rv < thresh) ++dark_cnt;
                    }
                    if (dark_cnt < 6) continue;

                    s32 contrast = bv - (ring_sum >> 3);
                    if (contrast < 28) continue;

                    s32 score = contrast * (1 + (bv - 215));
                    add_star(stars, &n_stars, bx, by, score, contrast, min_dist2);
                }
            }
        }
        MMU_UNMAP_FN(handle, &va);
    }

    if (n_stars == 0U) {
        return;
    }

    /* Pass 2: Render realistic optical 4-line (+/-45 deg) starburst + soft radial core halo */
    s32 base_len = (w_px * 130) / 1000;
    if (base_len < 36) base_len = 36;

    s32 base_hw = w_px / 290; /* ~40 px half-width (80 px full width) at base on 102MP */
    if (base_hw < 4) base_hw = 4;
    if (base_hw > 44) base_hw = 44;

    s32 base_core_r = w_px / 180; /* ~64 px soft radial core halo on 102MP */
    if (base_core_r < 6) base_core_r = 6;
    if (base_core_r > 72) base_core_r = 72;

    static const s8 sx_dir[4] = {  1, -1,  1, -1 };
    static const s8 sy_dir[4] = {  1, -1, -1,  1 };

    for (u64 chunk_phys = yc_phys64 & ~(u64)CHUNK_MASK; chunk_phys < end_phys64; chunk_phys += CHUNK_SIZE) {
        u64 c_start = (chunk_phys > yc_phys64) ? chunk_phys : yc_phys64;
        u64 c_end   = (chunk_phys + CHUNK_SIZE < end_phys64) ? (chunk_phys + CHUNK_SIZE) : end_phys64;
        u32 off0 = (u32)(c_start - yc_phys64);
        u32 off1 = (u32)(c_end - yc_phys64);
        s32 y0 = (s32)((off0 + (u32)stride_bytes - 1U) / (u32)stride_bytes);
        s32 y1 = (s32)(off1 / (u32)stride_bytes);
        if (y1 > h) y1 = h;
        if (y0 >= y1) continue;

        u32 any_overlap = 0U;
        for (u32 s = 0U; s < n_stars; ++s) {
            s32 c = stars[s].contrast;
            if (c > 190) c = 190;
            s32 rlen = (base_len * (120 + c)) / 310;
            if (stars[s].y + rlen >= y0 && stars[s].y - rlen < y1) {
                any_overlap = 1U;
                break;
            }
        }
        if (!any_overlap) continue;

        u32 va = 0U, handle = 0U;
        if (MMU_MAP_FN(0x15U, 0U, (u32)chunk_phys, (u32)(chunk_phys >> 32), CHUNK_SIZE, 1U, &va, &handle) != 0) {
            continue;
        }
        if (va != 0U) {
            for (u32 s = 0U; s < n_stars; ++s) {
                s32 cx = stars[s].x;
                s32 cy = stars[s].y;
                s32 c  = stars[s].contrast;
                if (c > 190) c = 190;

                s32 scale = 120 + c; /* 148..310 */
                s32 ray_len = (base_len * scale) / 310;
                if (ray_len < 20) ray_len = 20;
                if (cy + ray_len < y0 || cy - ray_len >= y1) continue;

                s32 star_hw = (base_hw * scale) / 310;
                if (star_hw < 4) star_hw = 4;

                /* 1) Soft radial optical core glow around the point light */
                s32 core_r = (base_core_r * scale) / 310;
                if (core_r >= 4 && cy + core_r >= y0 && cy - core_r < y1) {
                    s32 core_r2 = core_r * core_r;
                    s32 peak_halo = (155 * scale) / 310;
                    s32 hy0 = cy - core_r;
                    s32 hy1 = cy + core_r;
                    if (hy0 < y0) hy0 = y0;
                    if (hy1 >= y1) hy1 = y1 - 1;
                    for (s32 py = hy0; py <= hy1; ++py) {
                        s32 dy = py - cy;
                        s32 dy2 = dy * dy;
                        u8 *prow = (u8 *)(va + (u32)(yc_phys64 + (u64)(u32)py * (u64)(u32)stride_bytes - chunk_phys));
                        for (s32 dx = -core_r; dx <= core_r; ++dx) {
                            s32 r2 = dx * dx + dy2;
                            if (r2 >= core_r2) continue;
                            s32 xx = cx + dx;
                            if (xx < 0 || xx >= w_px) continue;
                            s32 g = 256 - (r2 * 256) / core_r2;
                            s32 g2 = (g * g) >> 8;
                            s32 alpha = (peak_halo * g2) >> 8;
                            screen_blend_y(prow, xx, alpha);
                        }
                    }
                }

                /* 2) Four wide, dual-layer feathered diagonal (+/-45 deg) diffraction beams */
                for (s32 d = 1; d < ray_len; ++d) {
                    s32 u = 256 - (d * 256) / ray_len;
                    /* Smooth optical falloff: mix of u^2.5 (soft tail) and u^3 (bright inner beam) */
                    s32 u2 = (u * u) >> 8;
                    s32 u3 = (u2 * u) >> 8;
                    s32 a_core = ((u2 * 70 + u3 * 215) >> 8);
                    a_core = (a_core * scale) / 310;
                    if (a_core > 240) a_core = 240;
                    if (a_core <= 1) break;

                    /* Beam width tapers smoothly from star_hw at core to 2 px at tip */
                    s32 hw = 2 + (((star_hw - 2) * (u2 + u)) >> 9);
                    s32 denom = hw + 1;

                    for (u32 dir = 0U; dir < 4U; ++dir) {
                        s32 py = cy + (s32)sy_dir[dir] * d;
                        if (py < y0 || py >= y1) continue;
                        s32 px = cx + (s32)sx_dir[dir] * d;
                        u8 *prow = (u8 *)(va + (u32)(yc_phys64 + (u64)(u32)py * (u64)(u32)stride_bytes - chunk_phys));
                        for (s32 k = -hw; k <= hw; ++k) {
                            s32 xx = px + k;
                            if (xx < 0 || xx >= w_px) continue;
                            s32 ak = (k < 0) ? -k : k;
                            s32 t = ((denom - ak) << 8) / denom;   /* 0..256 */
                            s32 soft  = (t * t) >> 8;              /* t^2 wide optical feather */
                            s32 spine = (soft * soft) >> 8;        /* t^4 bright central spine */
                            s32 prof  = (soft * 110 + spine * 165) >> 8;
                            s32 alpha = (a_core * prof) >> 8;
                            screen_blend_y(prow, xx, alpha);
                        }
                    }
                }
            }
        }
        MMU_UNMAP_FN(handle, &va);
    }

    /* Clean/flush CPU D-cache AFTER drawing so HW JPEG encoder & Postview DMA see all rays in DDR! */
    DCACHE_FLUSH_FN();
}

__attribute__((noinline, section(".text.starburst_cross4_body")))
void starburst_cross4_body(const u32 *r4_ptr, const u32 *out_desc) {
    if (!r4_ptr || !out_desc) return;
    const u8 *recf = (const u8 *)(*r4_ptr);
    if (!recf) return;

    /* Activate ONLY when Clarity == -3 */
    s8 clarity = *(const volatile s8 *)(recf + 0x5E6AU);
    if (clarity != (s8)-3) return;

    u32 yc_phys_lo   = out_desc[2]; /* +0x08: 34-bit YC422 physical addr low  */
    u32 yc_phys_hi   = out_desc[3]; /* +0x0c: 34-bit YC422 physical addr high (0..3) */
    u32 stride_bytes = out_desc[7]; /* +0x1c: bytes per row (23,296 B on 102MP 4:3!) */
    u32 w_bytes      = out_desc[8]; /* +0x20: width in bytes (23,296 B = 11,648*2) */
    u32 height       = out_desc[9]; /* +0x24: height in pixels (8,736 px) */
    u32 w_px         = w_bytes >> 1;

    if (yc_phys_hi > 3U || (yc_phys_lo == 0U && yc_phys_hi == 0U)) return;
    if (w_px < 320U || w_px > 16384U || height < 240U || height > 12288U) return;
    if (stride_bytes < w_bytes || stride_bytes > 32768U) return;

    u64 yc_phys64 = ((u64)yc_phys_hi << 32) | (u64)yc_phys_lo;
    starburst_chunked_yc(yc_phys64, (s32)w_px, (s32)height, (s32)stride_bytes);
}

/* Entry trampoline at 0x03EB9C48 (ARM32, called from 0x02306B1C replacing `bl 0x022F4A74`). */
__attribute__((naked, target("arm"), section(".text.starburst_cross4_tramp")))
void starburst_cross4_tramp(void) {
    __asm__ volatile(
        "push   {r0, r1, r2, r3, r4, lr}\n"
        "mov    r1, r6\n"
        "bl     starburst_cross4_body\n"
        "pop    {r0, r1, r2, r3, r4, lr}\n"
        "b      post_clarity_022f4a74\n"
    );
}
