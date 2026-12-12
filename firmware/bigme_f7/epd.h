#pragma once

#include <stdint.h>

#define EPD_WIDTH        1024
#define EPD_HEIGHT       600
#define EPD_IMAGE_BYTES  307200U  /* 1024 x 600 x 4bpp / 8 */

void epd_init(void);
/* Power the panel down and park its lines for hibernation. epd_init() on the
 * next boot restores them. */
void epd_suspend(void);
void epd_send_cmd(uint8_t cmd);
void epd_send_data(uint8_t data);
void epd_wait_busy(void);
void epd_refresh(void);
/* Draw msg (common/all/messages.h layout) on a white screen and refresh. */
void epd_show_text(const char *msg);