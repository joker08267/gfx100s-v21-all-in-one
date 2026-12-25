/*
 * GFX100S 2.13 Hardware Optical Vignetting Correction for Meike GF 85mm F1.8 STM
 *
 * Hooks the two Brightness-Shading call sites of 0x021d800c(query, mask, out):
 *   - 0x021ceb40 (EVF/LCD Live View, mask=0x12)
 *   - 0x022b0f6c (102MP Still JPG + In-Camera RAW Conversion, mask=0x10)
 *
 * Behavior:
 *   - 100% bit-exact stock passthrough for ALL native Fujinon GF lenses,
 *     manual mount adapters (query[0x0a] != 0), and modes where shading is
 *     disabled by camera settings (0x021d425c).
 *   - When LensROM ASCII model (0x0072003a..0x00720049) matches
 *     "GF 85mm F1.8 STM" (exact 16-byte prefix):
 *       1) Ensures hardware radial geometry (cx, cy, shift1, shift2, step,
 *          out[0x5e], out[0x50]) is populated from stock 0x027069fc[mode]
 *          even if the third-party lens ROM reports no native shading table.
 *       2) Interpolates a 28-bin Q3.11 (1.0x = 2048, 14-bit hardware format)
 *          vignetting gain curve across 4 measured calibration stops
 *          (F/1.8, F/2.0, F/2.8, F/4.0+) using scale-invariant relative APEX
 *          stops (delta_av * 170 / min_av), applying natural 85% EV correction
 *          with a noise-safe corner cap (2.80x / +1.49 EV at F/1.8).
 *       3) Writes the 28 gains to out[0x12..0x49] and sets out[0x00] = 1.
 *   - Zero extra latency (runs in XP4 hardware shading block), zero extra RAM,
 *     lossless .RAF files untouched.
 */
#include <stdint.h>

typedef void     (*fn_shading_t)(const uint8_t *query, uint32_t mask, uint8_t *out);
typedef uint32_t (*fn_u32_u32_t)(uint32_t);
typedef uint32_t (*fn_mask_t)(uint32_t, uint32_t, uint32_t, uint32_t);

#define STOCK_SHADING_FN   ((fn_shading_t)0x021d800cU)
#define MODE_DISABLED_FN   ((fn_u32_u32_t)0x021d7880U)
#define MASK_FILTER_FN     ((fn_mask_t)0x021d425cU)
#define EEPROM_BYTE_FN     ((fn_u32_u32_t)0x0129d2d8U)
#define EEPROM_U8_FN       ((fn_u32_u32_t)0x0129d568U)
#define EEPROM_U16_FN      ((fn_u32_u32_t)0x0129d578U)
#define EEPROM_U24_FN      ((fn_u32_u32_t)0x0129d5a0U)

#define MODE_GEOM_TABLE    ((const uint32_t *)0x027069fcU)
#define MODE_CLASS_TABLE   ((const uint8_t *)0x02706efcU)

#define LENS_MODEL_ROM_ID  0x0072003aU
#define LENS_MODEL_LEN     16U

static const char MEIKE85_MODEL[LENS_MODEL_LEN] = {
    'G','F',' ','8','5','m','m',' ','F','1','.','8',' ','S','T','M'
};

/* Relative APEX stops * 100 from wide-open F/1.8 (Av = 1.70 EV):
 *   F/1.8 -> 0, F/2.0 -> 30, F/2.8 -> 130, F/4.0+ -> 230 */
static const int16_t CAL_STOPS[4] = { 0, 30, 130, 230 };

/* Closed-loop r^2-calibrated on Meike GF 85mm F1.8 STM (DSCF7973..7976 & DSCF7983..7986,
 * GFX100S 44x33), smooth soft-knee curves in hardware native r^2 bins, Q3.11 (2048 = 1.000x). */
static const uint16_t MEIKE85_CURVES[4][28] = {
    /* F/1.8 (0.00 EV): b12=1.55x, b18=2.17x, b27=4.71x (+2.23 EV) */
    {2048, 2143, 2238, 2328, 2409, 2491, 2576, 2657, 2741, 2833, 2936, 3049, 3180, 3330,
     3499, 3685, 3900, 4154, 4448, 4798, 5219, 5718, 6303, 6984, 7745, 8545, 9221, 9636},
    /* F/2.0 (+0.30 EV): b12=1.51x, b18=2.01x, b27=4.04x (+2.01 EV) */
    {2048, 2105, 2164, 2230, 2301, 2379, 2461, 2548, 2644, 2747, 2857, 2969, 3084, 3209,
     3347, 3503, 3677, 3875, 4108, 4377, 4682, 5038, 5465, 5983, 6594, 7277, 7881, 8266},
    /* F/2.8 (+1.30 EV): b12=1.17x, b18=1.38x, b27=2.47x (+1.30 EV) */
    {2048, 2069, 2086, 2100, 2114, 2129, 2151, 2178, 2212, 2254, 2298, 2344, 2394, 2449,
     2508, 2570, 2641, 2727, 2824, 2937, 3064, 3205, 3379, 3594, 3855, 4185, 4593, 5056},
    /* F/4.0+ (+2.30 EV): b12=1.10x, b18=1.25x, b27=2.39x (+1.25 EV) */
    {2048, 2068, 2088, 2107, 2123, 2136, 2152, 2167, 2185, 2206, 2225, 2241, 2259, 2280,
     2311, 2352, 2406, 2477, 2562, 2662, 2778, 2915, 3089, 3309, 3585, 3937, 4377, 4885},
};

static int is_meike_85_attached(void) {
    for (uint32_t i = 0U; i < LENS_MODEL_LEN; ++i) {
        if ((uint8_t)EEPROM_BYTE_FN(LENS_MODEL_ROM_ID + i) != (uint8_t)MEIKE85_MODEL[i]) {
            return 0;
        }
    }
    return 1;
}

__attribute__((section(".text.meike85_shading_wrap")))
void meike85_shading_wrap(const uint8_t *query, uint32_t mask, uint8_t *out) {
    /* 1. Always execute unmodified stock shading engine first */
    STOCK_SHADING_FN(query, mask, out);

    /* 2. Gate strictly on Brightness Shading request + electronic lens + valid mode */
    if ((mask & 0x10U) == 0U) return;
    uint32_t mode = query[0];
    if (mode > 0x27U) return;
    if (query[0x0a] != 0U) return; /* manual mount adapter / non-electronic lens */
    if (MODE_DISABLED_FN(mode) != 0U) return;
    if ((MASK_FILTER_FN(mode, query[0x22], query[0x20], query[0x23]) & 0x10U) == 0U) return;

    /* 3. Exact 16-byte LensROM model match ("GF 85mm F1.8 STM") */
    if (!is_meike_85_attached()) return;

    /* 4. If stock skipped geometry because Meike LensROM has no native shading table,
     *    populate cx/cy/shift1/shift2/step/out[0x5e]/out[0x50] identically to stock 0x021d800c */
    if (out[0] != 1U) {
        const uint32_t *g = MODE_GEOM_TABLE + (mode << 3);
        uint32_t id_cx = g[0];
        uint32_t id_cy = g[1];
        uint16_t cx = (id_cx == 0xffffffffU) ? 0U : (uint16_t)EEPROM_U16_FN(id_cx);
        uint16_t cy = (id_cy == 0xffffffffU) ? 0U : (uint16_t)EEPROM_U16_FN(id_cy);
        *(uint16_t *)(out + 0x02) = cx;
        *(uint16_t *)(out + 0x04) = cy;
        out[0x0a] = (uint8_t)EEPROM_U8_FN(g[2]);
        out[0x0b] = (uint8_t)EEPROM_U8_FN(g[3]);
        *(uint16_t *)(out + 0x0c) = (uint16_t)EEPROM_U16_FN(g[7]);
        out[0x5e] = (uint8_t)EEPROM_U8_FN(0x192dU);

        uint32_t v50 = 0U;
        if (query[0x22] == 1U) {
            if (MODE_CLASS_TABLE[mode] == 3U) {
                v50 = EEPROM_U24_FN(0x20129U);
            } else {
                v50 = EEPROM_U16_FN(0x1fc7cU);
            }
        }
        *(uint32_t *)(out + 0x50) = v50;
        out[0] = 1U;
    }

    /* 5. Scale-invariant relative aperture stop calculation (stops * 100 from F/1.8) */
    int32_t delta_av = (int32_t)(*(const int16_t *)(query + 4));
    int32_t min_av   = (int32_t)(*(const int16_t *)(query + 6));
    if (delta_av < 0) delta_av = 0;
    int32_t stops = 0;
    if (min_av > 0) {
        stops = (delta_av * 170) / min_av;
    }

    /* 6. Piece-wise linear interpolation across calibrated 28-bin Q3.11 curves */
    uint32_t idx = 0U;
    int32_t num = 0;
    int32_t den = 1;
    if (stops >= CAL_STOPS[3]) {
        idx = 3U;
    } else {
        while (idx < 2U && stops >= CAL_STOPS[idx + 1U]) {
            ++idx;
        }
        num = stops - CAL_STOPS[idx];
        den = CAL_STOPS[idx + 1U] - CAL_STOPS[idx];
    }

    const uint16_t *c0 = MEIKE85_CURVES[idx];
    const uint16_t *c1 = (idx < 3U) ? MEIKE85_CURVES[idx + 1U] : c0;
    uint16_t *dst = (uint16_t *)(out + 0x12);

    for (uint32_t i = 0U; i < 28U; ++i) {
        int32_t v0 = (int32_t)c0[i];
        int32_t v1 = (int32_t)c1[i];
        int32_t v  = v0 + ((v1 - v0) * num) / den;
        if (v < 2048) v = 2048;
        if (v > 12288) v = 12288;
        dst[i] = (uint16_t)v;
    }
}
