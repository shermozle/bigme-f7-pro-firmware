/*
 * EK79655 EPD driver for Bigme F7 (XR872AT)
 *
 * Pin assignments confirmed by exhaustive disassembly of original firmware
 * (01_boot_payload.bin, functions EpaperIO_Init/epd_step1/RST_pulse/EPD_step2):
 *
 *   PA8  = static LOW output  (purpose unknown, never toggled)
 *   PA9  = BUSY               (input, pull-up, HIGH = ready)
 *   PA13 = RST                (output, active low — double pulse on init)
 *   PA15 = static LOW output  (purpose unknown, never toggled)
 *   PA16 = static HIGH output (purpose unknown, never toggled)
 *   PA19 = MOSI/DC            (output, 9-bit SPI: first bit = D/C flag)
 *   PA21 = SCLK               (output, idle LOW)
 *   PA22 = CS                 (output, active low)
 *   PB17 = POWER_EN           (output, active high — on during entire EPD session)
 *
 * RST double-pulse sequence (from RST_pulse fn at 0x002071E8 in original firmware):
 *   PA13=LOW → 100ms → PA13=HIGH → 100ms → PA13=LOW → 100ms → PA13=HIGH
 *
 * 9-bit SPI: CS low per byte, first bit = D/C, then 8 data bits MSB first,
 * SCLK idles LOW, data sampled on rising edge.
 */

#include "epd.h"
#include "driver/chip/hal_gpio.h"
#include "kernel/os/os.h"

#include "messages.h"     /* common/all: message layout */
#include "text_render.h"  /* common/all: row renderer */

/* Port A pins */
#define EPD_PIN_PA8     GPIO_PIN_8
#define EPD_PIN_BUSY    GPIO_PIN_9
#define EPD_PIN_RST     GPIO_PIN_13
#define EPD_PIN_PA15    GPIO_PIN_15
#define EPD_PIN_PA16    GPIO_PIN_16
#define EPD_PIN_MOSI    GPIO_PIN_19
#define EPD_PIN_CLK     GPIO_PIN_21
#define EPD_PIN_CS_L    GPIO_PIN_3   /* left 512x600 controller */
#define EPD_PIN_CS_R    GPIO_PIN_7   /* right 512x600 controller */

/* Port B pins */
#define EPD_PIN_POWER   GPIO_PIN_17  /* PB17 */

/* -------------------------------------------------------------------------
 * Low-level GPIO helpers
 * ---------------------------------------------------------------------- */

static inline void pa_set(GPIO_Pin pin, uint8_t high)
{
    HAL_GPIO_WritePin(GPIO_PORT_A, pin, high ? GPIO_PIN_HIGH : GPIO_PIN_LOW);
}

static inline uint8_t pa_get(GPIO_Pin pin)
{
    return (uint8_t)HAL_GPIO_ReadPin(GPIO_PORT_A, pin);
}

static void pa_out(GPIO_Pin pin)
{
    GPIO_InitParam p;
    p.mode    = GPIOx_Pn_F1_OUTPUT;
    p.driving = GPIO_DRIVING_LEVEL_1;
    p.pull    = GPIO_PULL_NONE;
    HAL_GPIO_Init(GPIO_PORT_A, pin, &p);
}

static void pa_in_pullup(GPIO_Pin pin)
{
    GPIO_InitParam p;
    p.mode    = GPIOx_Pn_F0_INPUT;
    p.driving = GPIO_DRIVING_LEVEL_1;
    p.pull    = GPIO_PULL_UP;
    HAL_GPIO_Init(GPIO_PORT_A, pin, &p);
}

static void pa_in_pulldown(GPIO_Pin pin)
{
    GPIO_InitParam p;
    p.mode    = GPIOx_Pn_F0_INPUT;
    p.driving = GPIO_DRIVING_LEVEL_1;
    p.pull    = GPIO_PULL_DOWN;
    HAL_GPIO_Init(GPIO_PORT_A, pin, &p);
}

static void pb17_out(void)
{
    GPIO_InitParam p;
    p.mode    = GPIOx_Pn_F1_OUTPUT;
    p.driving = GPIO_DRIVING_LEVEL_3;  /* max drive, matches original firmware */
    p.pull    = GPIO_PULL_UP;
    HAL_GPIO_Init(GPIO_PORT_B, EPD_PIN_POWER, &p);
}

static void pb17_in_pulldown(void)
{
    GPIO_InitParam p;
    p.mode    = GPIOx_Pn_F0_INPUT;
    p.driving = GPIO_DRIVING_LEVEL_1;
    p.pull    = GPIO_PULL_DOWN;
    HAL_GPIO_Init(GPIO_PORT_B, EPD_PIN_POWER, &p);
}

/* -------------------------------------------------------------------------
 * SPI primitives
 * ---------------------------------------------------------------------- */

static inline void clk_pulse(void)
{
    pa_set(EPD_PIN_CLK, 1);
    pa_set(EPD_PIN_CLK, 0);
}

void epd_wait_busy(void)
{
    while (!pa_get(EPD_PIN_BUSY))
        ;
}

/* The F7 Pro has two 512x600 controllers. Each 1024-pixel row is sent as
 * 256 bytes to the left controller followed by 256 bytes to the right.
 * This is the alternation at 0x209CAA..0x209CD6 in the OEM firmware. */
static uint32_t epd_image_pos;
static uint8_t  epd_in_image;

static void epd_write_byte(uint8_t value, uint8_t dc, GPIO_Pin cs)
{
    pa_set(cs, 0);
    pa_set(EPD_PIN_MOSI, dc);
    clk_pulse();
    for (int i = 7; i >= 0; i--) {
        pa_set(EPD_PIN_MOSI, (value >> i) & 1);
        clk_pulse();
    }
    pa_set(EPD_PIN_MOSI, 0);
    pa_set(cs, 1);
}

void epd_send_cmd(uint8_t cmd)
{
    /* Commands and their parameters go to both controllers. */
    pa_set(EPD_PIN_CS_L, 0);
    pa_set(EPD_PIN_CS_R, 0);
    pa_set(EPD_PIN_MOSI, 0);
    clk_pulse();
    for (int i = 7; i >= 0; i--) {
        pa_set(EPD_PIN_MOSI, (cmd >> i) & 1);
        clk_pulse();
    }
    pa_set(EPD_PIN_MOSI, 0);
    pa_set(EPD_PIN_CS_L, 1);
    pa_set(EPD_PIN_CS_R, 1);

    if (cmd == 0x10) {
        epd_image_pos = 0;
        epd_in_image = 1;
    } else {
        epd_in_image = 0;
    }
}

void epd_send_data(uint8_t data)
{
    GPIO_Pin cs;

    if (epd_in_image) {
        /* SHL=0 swaps the two halves on the wire, so send each row's first 256
         * bytes (the page's left half) to PA7 and its second 256 to PA3. */
        cs = (epd_image_pos & 0x100) ? EPD_PIN_CS_L : EPD_PIN_CS_R;
        epd_image_pos++;
    } else {
        /* For setup parameters, write both controllers. */
        pa_set(EPD_PIN_CS_R, 0);
        epd_write_byte(data, 1, EPD_PIN_CS_L);
        pa_set(EPD_PIN_CS_R, 1);
        return;
    }

    epd_write_byte(data, 1, cs);
}

/* -------------------------------------------------------------------------
 * Hardware init — matches EpaperIO_Init + epd_step1 in original firmware
 * ---------------------------------------------------------------------- */

static void epd_hw_init(void)
{
    /* Configure all pins (order matches EpaperIO_Init at 0x00206F94) */
    pa_out(EPD_PIN_PA8);
    pa_out(EPD_PIN_RST);
    pa_out(EPD_PIN_CS_L);
    pa_out(EPD_PIN_CS_R);
    pa_out(EPD_PIN_CLK);
    pa_out(EPD_PIN_MOSI);
    pa_out(EPD_PIN_PA16);
    pa_out(EPD_PIN_PA15);
    pa_in_pullup(EPD_PIN_BUSY);
    pb17_out();

    /* Set initial states (matches epd_step1 at 0x00207024) */
    pa_set(EPD_PIN_CLK,  0);    /* SCLK idle LOW */
    pa_set(EPD_PIN_MOSI, 1);    /* MOSI HIGH */
    pa_set(EPD_PIN_CS_L, 1);
    pa_set(EPD_PIN_CS_R, 1);
    pa_set(EPD_PIN_PA16, 1);    /* static HIGH */
    pa_set(EPD_PIN_PA15, 0);    /* static LOW */
    pa_set(EPD_PIN_PA8,  0);    /* static LOW */
    pa_set(EPD_PIN_RST,  1);    /* RST deasserted */
    HAL_GPIO_WritePin(GPIO_PORT_B, EPD_PIN_POWER, GPIO_PIN_HIGH);  /* power on */
    /* App note Fig 10: 20ms between VDD and first RSTN_L for rail stabilisation.
     * OEM firmware skips this but the spec calls it out explicitly. */
    OS_MSleep(20);
}

/* -------------------------------------------------------------------------
 * RST pulse — matches RST_pulse fn at 0x002071E8 in original firmware
 *
 * Double low-pulse: LOW→100ms→HIGH→100ms→LOW→100ms→HIGH
 * Called at the very start of EPD_step2, before wait_busy.
 * ---------------------------------------------------------------------- */

static void epd_rst_pulse(void)
{
    /* Single reset pulse used by this unit's OEM routine at 0x209AF6. */
    pa_set(EPD_PIN_RST, 0);  OS_MSleep(100);
    pa_set(EPD_PIN_RST, 1);  OS_MSleep(100);
}

/* -------------------------------------------------------------------------
 * EK79655 init sequence — byte-for-byte match with EPD_step2 at 0x00207228
 * ---------------------------------------------------------------------- */

static void epd_run_init_sequence(void)
{
    /* Exact order from this unit's OEM init routine at 0x209B1C. */
    epd_rst_pulse();

    epd_send_cmd(0xAA);
    epd_send_data(0x49); epd_send_data(0x55); epd_send_data(0x20);
    epd_send_data(0x08); epd_send_data(0x09); epd_send_data(0x18);

    /* PSR: UD (bit 3) and SHL (bit 2) select the controller's scan direction.
     * The OEM sets both (0x5F) and feeds its own frames bottom-up; our client
     * streams Fugleramme's row-major E6 payload top-down. Clearing UD (0x53 vs
     * 0x57) makes the rows land top-down. Clearing SHL too is what stops each
     * 512-pixel half being mirrored: with SHL set the text reads backwards.
     * SHL=0 does swap the two halves on the wire, so epd_send_data() sends each
     * row's first 256-byte half to PA7 and its second to PA3. Bits 1 and 0
     * (SHD/RST) must stay set or the controller shuts down; that is why the
     * earlier 0x55 attempt never redrew. */
    epd_send_cmd(0x00); epd_send_data(0x53); epd_send_data(0x69);
    epd_wait_busy();

    epd_send_cmd(0xE0); epd_send_data(0x01);
    epd_wait_busy();

    epd_send_cmd(0x01); epd_send_data(0x3F);
    epd_send_cmd(0x03);
    epd_send_data(0x00); epd_send_data(0x54);
    epd_send_data(0x00); epd_send_data(0x44);

    epd_send_cmd(0x05);
    epd_send_data(0x40); epd_send_data(0x1F);
    epd_send_data(0x1F); epd_send_data(0x2C);

    epd_send_cmd(0x06);
    epd_send_data(0x6F); epd_send_data(0x1F);
    epd_send_data(0x16); epd_send_data(0x25);

    epd_send_cmd(0x08);
    epd_send_data(0x6F); epd_send_data(0x1F);
    epd_send_data(0x1F); epd_send_data(0x22);

    epd_send_cmd(0x13); epd_send_data(0x00); epd_send_data(0x04);
    epd_send_cmd(0x30); epd_send_data(0x08);
    epd_send_cmd(0x41); epd_send_data(0x00);
    epd_send_cmd(0x50); epd_send_data(0x3F);
    epd_send_cmd(0x60); epd_send_data(0x02); epd_send_data(0x00);

    /* Each controller owns 512x600 pixels; together they make 1024x600. */
    epd_send_cmd(0x61);
    epd_send_data(0x02); epd_send_data(0x00);
    epd_send_data(0x02); epd_send_data(0x58);
    epd_wait_busy();

    epd_send_cmd(0x84); epd_send_data(0x01);
    epd_send_cmd(0x86); epd_send_data(0x00);
    epd_send_cmd(0xE3); epd_send_data(0x2F);
    epd_send_cmd(0xE5); epd_send_data(0x00);
}

/* -------------------------------------------------------------------------
 * Public API
 * ---------------------------------------------------------------------- */

void epd_init(void)
{
    epd_hw_init();
    epd_run_init_sequence();
}

/*
 * End the EPD session before hibernation. epd_refresh() has already sent POF to
 * the controllers; this drops the panel's external supply (PB17) and parks its
 * lines, so the boost converter does not run through the sleep and flatten the
 * battery. epd_init() restores everything on the next boot.
 */
void epd_suspend(void)
{
    HAL_GPIO_WritePin(GPIO_PORT_B, EPD_PIN_POWER, GPIO_PIN_LOW);
    pb17_in_pulldown();

    pa_in_pulldown(EPD_PIN_PA8);
    pa_in_pulldown(EPD_PIN_RST);
    pa_in_pulldown(EPD_PIN_CS_L);
    pa_in_pulldown(EPD_PIN_CS_R);
    pa_in_pulldown(EPD_PIN_CLK);
    pa_in_pulldown(EPD_PIN_MOSI);
    pa_in_pulldown(EPD_PIN_PA16);
    pa_in_pulldown(EPD_PIN_PA15);
    pa_in_pulldown(EPD_PIN_BUSY);
}

/*
 * Complete display refresh. Call after streaming 192000 bytes via
 * epd_send_cmd(0x10) + epd_send_data() × 192000.
 *
 * Sequence from send_image_data fn at 0x0020736C in original firmware:
 *   PON → wait_busy → BTST(pre-refresh) → DRF → wait_busy(~30s) → POF → wait_busy
 */
void epd_refresh(void)
{
    /* Refresh sequence from this unit's OEM routine at 0x209CD8. */
    epd_send_cmd(0x04); epd_send_data(0x00);
    OS_MSleep(100);
    epd_wait_busy();

    epd_send_cmd(0x12); epd_send_data(0x00);
    OS_MSleep(100);
    epd_wait_busy();

    epd_send_cmd(0x02); epd_send_data(0x00);
    OS_MSleep(100);
    epd_wait_busy();
}

/*
 * Put a message on the glass (common/all/messages.h). There is no RAM for a
 * 192 KB framebuffer, so each row is rendered on the fly and streamed straight
 * into the controller, exactly as an image is; the layout is the same as the
 * ESP32 boards' framebuffer path (text_render.h).
 */
void epd_show_text(const char *msg)
{
    static uint8_t row[EPD_WIDTH / 2];

    epd_send_cmd(0x10);                              /* DTM: data start transmission */
    for (int y = 0; y < EPD_HEIGHT; y++) {
        text_render_row(row, EPD_WIDTH, EPD_HEIGHT, y, HOKKU_MSG_X, HOKKU_MSG_Y, msg,
                        HOKKU_MSG_COLOR, HOKKU_MSG_BG, HOKKU_MSG_SCALE);
        for (int i = 0; i < EPD_WIDTH / 2; i++)
            epd_send_data(row[i]);
    }
    epd_refresh();
}