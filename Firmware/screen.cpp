#include "screen.h"

#include <initializer_list>

#include "hardware/spi.h"
#include "pico/critical_section.h"
#include "pico/multicore.h"
#include "pico/stdlib.h"

namespace screen {
namespace {
// Screen H1 -> base P1 / R23 -> RP2350A U2, per the two board netlists.
constexpr uint bl = 20, cs = 21, dc = 22, rst = 23, sck = 26, mosi = 27;
constexpr uint init_spi_hz = 2'000'000, refresh_us = 100'000;
constexpr uint8_t madctl = MAGX_LCD_MADCTL;
constexpr unsigned x_offset = MAGX_LCD_X_OFFSET, y_offset = MAGX_LCD_Y_OFFSET;
constexpr bool swap_axes = madctl & 0x20;
constexpr unsigned ram_width = swap_axes ? 320 : 240, ram_height = swap_axes ? 240 : 320;
static_assert(x_offset <= ram_width - heatmap::screen_width);
static_assert(y_offset <= ram_height - heatmap::screen_height);

critical_section_t mailbox_lock;
heatmap::Frame mailbox;

void output(uint pin, bool level) {
    gpio_init(pin);
    gpio_put(pin, level);
    gpio_set_dir(pin, GPIO_OUT);
}

void command(uint8_t opcode, std::initializer_list<uint8_t> args = {}) {
    gpio_put(dc, false);
    gpio_put(cs, false);
    spi_write_blocking(spi1, &opcode, 1);
    if (args.size()) {
        gpio_put(dc, true);
        spi_write_blocking(spi1, args.begin(), args.size());
    }
    gpio_put(cs, true);
    busy_wait_us_32(1);  // The module requires a 40 ns minimum CS high pulse.
}

void init_panel() {
    output(cs, true);
    output(dc, false);
    output(rst, false);
    spi_init(spi1, init_spi_hz);
    spi_set_format(spi1, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);
    gpio_set_function(sck, GPIO_FUNC_SPI);
    gpio_set_function(mosi, GPIO_FUNC_SPI);
    sleep_ms(20);
    gpio_put(rst, true);
    sleep_ms(120);
    command(0x11);  // SLPOUT
    sleep_ms(120);
    command(0x3a, {0x55});  // COLMOD: RGB565.
    command(0x36, {madctl});
    command(0x21);  // INVON for this IPS panel.
    command(0x13);  // NORON
}

void begin_pixels(unsigned x, unsigned y, unsigned width, unsigned height) {
    const unsigned last_x = x + width - 1, last_y = y + height - 1;
    command(0x2a, {uint8_t(x >> 8), uint8_t(x), uint8_t(last_x >> 8), uint8_t(last_x)});  // CASET
    command(0x2b, {uint8_t(y >> 8), uint8_t(y), uint8_t(last_y >> 8), uint8_t(last_y)});  // RASET

    constexpr uint8_t ramwr = 0x2c;
    gpio_put(dc, false);
    gpio_put(cs, false);
    spi_write_blocking(spi1, &ramwr, 1);
    gpio_put(dc, true);
}

void draw_startup_bars() {
    // Cover all GRAM so the test does not depend on the 240x240 viewport offset.
    constexpr uint16_t colors[] = {0x0000, 0xf800, 0x07e0, 0x001f, 0xffff};
    static std::array<uint8_t, 2 * ram_width> bytes;
    for (unsigned x = 0; x < ram_width; ++x) {
        const uint16_t color = colors[x * std::size(colors) / ram_width];
        bytes[2 * x] = color >> 8;
        bytes[2 * x + 1] = color & 0xff;
    }
    begin_pixels(0, 0, ram_width, ram_height);
    for (unsigned y = 0; y < ram_height; ++y) spi_write_blocking(spi1, bytes.data(), bytes.size());
    gpio_put(cs, true);
    busy_wait_us_32(1);
    command(0x29);  // DISPON
}

void draw(const heatmap::Plot &plot) {
    begin_pixels(x_offset, y_offset, heatmap::screen_width, heatmap::screen_height);
    static heatmap::Row row;
    static std::array<uint8_t, 2 * heatmap::screen_width> bytes;
    for (unsigned y = 0; y < heatmap::screen_height; ++y) {
        plot.draw_row(y, row);
        for (unsigned x = 0; x < row.size(); ++x) {
            bytes[2 * x] = row[x] >> 8;
            bytes[2 * x + 1] = row[x] & 0xff;
        }
        spi_write_blocking(spi1, bytes.data(), bytes.size());
    }
    gpio_put(cs, true);
}

void run() {
    sleep_ms(700);  // Leave the startup bars visible while core 0 starts scanning.
    spi_set_baudrate(spi1, MAGX_LCD_SPI_HZ);
    static heatmap::Plot plot;
    while (true) {
        const absolute_time_t deadline = make_timeout_time_us(refresh_us);
        heatmap::Frame frame;
        critical_section_enter_blocking(&mailbox_lock);
        frame = mailbox;
        critical_section_exit(&mailbox_lock);
        plot.update(frame);
        draw(plot);
        sleep_until(deadline);
    }
}
}  // namespace

void start() {
    output(bl, true);  // Independent of LCD commands, core 1 and sensor scans.
    init_panel();
    draw_startup_bars();
    critical_section_init(&mailbox_lock);
    multicore_launch_core1(run);
}

void publish(const heatmap::Frame &frame) {
    critical_section_enter_blocking(&mailbox_lock);
    mailbox = frame;
    critical_section_exit(&mailbox_lock);
}
}  // namespace screen
