#include <array>
#include <cstdint>
#include <cstdio>
#include <initializer_list>

#include "hardware/spi.h"
#include "pico/stdlib.h"

namespace {
// GPIO numbers from the screen H1 / base P1 net connections.
constexpr uint bl = 20, cs = 21, dc = 22, rst = 23, sck = 26, mosi = 27;
constexpr uint spi_hz = 2'000'000;
constexpr unsigned ram_width = 240, ram_height = 320;

void output(uint pin, bool high) {
    gpio_init(pin);
    gpio_put(pin, high);
    gpio_set_dir(pin, GPIO_OUT);
}

void command(uint8_t opcode, std::initializer_list<uint8_t> args = {}) {
    gpio_put(dc, false);
    gpio_put(cs, false);
    busy_wait_us_32(1);
    spi_write_blocking(spi1, &opcode, 1);
    if (args.size()) {
        gpio_put(dc, true);
        busy_wait_us_32(1);
        spi_write_blocking(spi1, args.begin(), args.size());
    }
    busy_wait_us_32(1);
    gpio_put(cs, true);
    busy_wait_us_32(1);
}

void init_panel() {
    output(cs, true);
    output(dc, false);
    output(rst, false);
    spi_init(spi1, spi_hz);
    spi_set_format(spi1, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);
    gpio_set_function(sck, GPIO_FUNC_SPI);
    gpio_set_function(mosi, GPIO_FUNC_SPI);
    sleep_ms(20);
    gpio_put(rst, true);
    sleep_ms(120);

    command(0x11);          // SLPOUT
    sleep_ms(120);
    command(0x3a, {0x55});  // RGB565
    command(0x36, {0x00});  // MADCTL
    command(0x21);          // INVON
    command(0x13);          // NORON
}

void fill(uint16_t color) {
    // Paint the entire controller RAM, regardless of the visible row offset.
    constexpr unsigned x_end = ram_width - 1, y_end = ram_height - 1;
    command(0x2a, {0, 0, x_end >> 8, x_end & 0xff});  // CASET
    command(0x2b, {0, 0, y_end >> 8, y_end & 0xff});  // RASET

    std::array<uint8_t, ram_width * 2> row;
    for (unsigned x = 0; x < ram_width; ++x) {
        row[2 * x] = color >> 8;
        row[2 * x + 1] = color & 0xff;
    }

    const uint8_t ramwr = 0x2c;
    gpio_put(dc, false);
    gpio_put(cs, false);
    busy_wait_us_32(1);
    spi_write_blocking(spi1, &ramwr, 1);
    gpio_put(dc, true);
    busy_wait_us_32(1);
    for (unsigned y = 0; y < ram_height; ++y) spi_write_blocking(spi1, row.data(), row.size());
    busy_wait_us_32(1);
    gpio_put(cs, true);
    busy_wait_us_32(1);
}
}  // namespace

int main() {
    output(bl, true);
    stdio_init_all();  // Optional USB diagnostics; no host is required.
    for (unsigned i = 0; i < 3; ++i) {
        gpio_put(bl, true);
        std::puts("MAGX LCD TEST: BL high");
        sleep_ms(3000);
        gpio_put(bl, false);
        std::puts("MAGX LCD TEST: BL low");
        sleep_ms(2000);
    }

    gpio_put(bl, true);
    std::puts("MAGX LCD TEST: BL stays high; initializing ST7789V2");
    init_panel();
    fill(0xffff);
    command(0x29);  // DISPON after white is in GRAM.
    std::puts("MAGX LCD TEST: sent white");
    sleep_ms(2000);

    constexpr uint16_t colors[] = {0xf800, 0x07e0, 0x001f, 0xffff};
    constexpr const char *names[] = {"red", "green", "blue", "white"};
    while (true) {
        for (unsigned i = 0; i < std::size(colors); ++i) {
            fill(colors[i]);
            std::printf("MAGX LCD TEST: sent %s\n", names[i]);
            sleep_ms(2000);
        }
    }
}
