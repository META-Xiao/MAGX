#include <array>
#include <cstddef>
#include <cstdint>

#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/pio.h"
#include "pico/stdio_usb.h"
#include "pico/stdlib.h"
#include "matrix.pio.h"
#include "screen.h"

namespace {
constexpr std::array<uint, 6> scl{14, 13, 12, 11, 10, 9};
constexpr std::array<uint, 9> sda{4, 5, 3, 2, 1, 0, 6, 7, 8};
constexpr uint32_t sda_mask = 0x01ff, scl_mask = 0x7e00, sample_flag = 0x8000;
constexpr uint32_t period_us = 6'667, baseline_us = 20'000'000;
constexpr uint32_t idle_period_us = 50'000;
constexpr uint32_t i2c_hz = 150'000;
constexpr uint8_t address = 0x7c, id = 0x90, status = 0x09, xyz = 0x01;
constexpr uint8_t ctrl1 = 0x0a, ctrl2 = 0x0b, normal = 0x61, odr = 0x40;
enum SensorFault : uint8_t {
    not_configured = 1u << 0,
    status_failed = 1u << 1,
    not_ready = heatmap::not_ready,
    overflowed = 1u << 3,
    xyz_failed = 1u << 4,
};

struct Wave {
    std::array<uint32_t, 350> words{};
    uint count = 0, samples = 0;
};

void make_wave(Wave &wave, uint gpio, uint32_t selected, uint8_t reg = 0,
               uint read_len = 1, int value = -1, bool recovery = false) {
    wave.count = wave.samples = 0;
    const uint32_t high = scl_mask ^ (1u << gpio);
    uint32_t prev = 0;
    auto phase = [&](uint32_t dirs, bool sample = false) {
        wave.words[wave.count++] = dirs | (sample ? sample_flag : 0);
        wave.samples += sample;
    };
    auto pulse = [&](uint32_t dirs, bool sample = true) {
        phase(scl_mask | prev);
        phase(scl_mask | dirs);
        phase(high | dirs);
        phase(high | dirs, sample);
        prev = dirs;
    };
    auto start = [&] {
        phase(scl_mask | prev);
        phase(scl_mask);
        phase(high);
        phase(high, true);
        phase(high | selected);
        phase(high | selected);
        prev = selected;
    };
    auto send = [&](uint8_t byte) {
        for (int bit = 7; bit >= 0; --bit) pulse(byte & (1u << bit) ? 0 : selected);
        pulse(0);
    };
    if (recovery) {
        for (uint i = 0; i < 9; ++i) pulse(0, false);
    } else {
        start();
        send(address << 1);
        send(reg);
        if (value >= 0) {
            send(static_cast<uint8_t>(value));
        } else {
            start();
            send((address << 1) | 1);
            for (uint i = 0; i < read_len; ++i) {
                for (uint b = 0; b < 8; ++b) pulse(0);
                pulse(i + 1 < read_len ? selected : 0);
            }
        }
    }
    phase(scl_mask | prev);
    phase(scl_mask | selected);
    phase(high | selected);
    phase(high | selected);
    phase(high);
    phase(high);
    phase(high, true);
    phase(scl_mask);
    phase(scl_mask, true);
}

class Matrix {
public:
    uint configure() {
        offset_ = pio_add_program(pio0, &matrix_phase_program);
        sm_ = pio_claim_unused_sm(pio0, true);
        tx_ = dma_claim_unused_channel(true);
        rx_ = dma_claim_unused_channel(true);
        config_ = matrix_phase_program_get_default_config(offset_);
        sm_config_set_out_pins(&config_, 0, 15);
        sm_config_set_in_pins(&config_, 0);
        sm_config_set_out_shift(&config_, true, false, 32);
        sm_config_set_in_shift(&config_, false, false, 32);
        sm_config_set_clkdiv(&config_, static_cast<float>(clock_get_hz(clk_sys)) / (28 * i2c_hz));
        for (uint gpio = 0; gpio < 15; ++gpio) {
            gpio_init(gpio);
            gpio_disable_pulls(gpio);
            pio_gpio_init(pio0, gpio);
        }
        reset_sm();

        tx_config_ = dma_channel_get_default_config(tx_);
        channel_config_set_transfer_data_size(&tx_config_, DMA_SIZE_32);
        channel_config_set_read_increment(&tx_config_, true);
        channel_config_set_write_increment(&tx_config_, false);
        channel_config_set_dreq(&tx_config_, pio_get_dreq(pio0, sm_, true));
        rx_config_ = dma_channel_get_default_config(rx_);
        channel_config_set_transfer_data_size(&rx_config_, DMA_SIZE_32);
        channel_config_set_read_increment(&rx_config_, false);
        channel_config_set_write_increment(&rx_config_, true);
        channel_config_set_dreq(&rx_config_, pio_get_dreq(pio0, sm_, false));

        uint total = 0;
        Wave scratch;
        for (uint row = 0; row < scl.size(); ++row) {
            make_wave(recovery_[row], scl[row], sda_mask, 0, 0, -1, true);
            exchange(recovery_[row]);
            make_wave(scratch, scl[row], sda_mask);
            uint32_t mask = read(scratch, row);
            for (uint gpio : sda) if (unpack(0, gpio) != id) mask &= ~(1u << gpio);
            auto write = [&](uint8_t reg, uint8_t value) {
                if (!mask) return;
                make_wave(scratch, scl[row], mask, reg, 0, value);
                mask &= exchange(scratch) ? ack(scratch, row, false) : 0;
            };
            write(ctrl1, 0);
            write(ctrl2, odr);
            write(ctrl1, normal);
            if (mask) {
                make_wave(scratch, scl[row], mask, ctrl1, 2);
                mask &= read(scratch, row);
                for (uint gpio : sda) {
                    if (unpack(0, gpio) != normal || unpack(1, gpio) != odr) mask &= ~(1u << gpio);
                }
            }
            enabled_[row] = mask;
            total += __builtin_popcount(mask);
            make_wave(status_[row], scl[row], mask, status);
            make_wave(data_[row], scl[row], mask, xyz, 6);
        }
        sleep_ms(100);
        return total;
    }

    // Fault flags and XYZ values both follow the PCB's row-major sensor order.
    void scan(uint8_t *faults, uint8_t *values) {
        for (uint row = 0; row < scl.size(); ++row) {
            const uint32_t enabled = enabled_[row];
            const uint32_t seen = enabled ? enabled & read(status_[row], row) : 0;
            const uint32_t ready = seen & samples_[29 + 7];  // DRDY, status bit 0.
            const uint32_t overflow = seen & samples_[29 + 6];  // OVFL, status bit 1.
            const uint32_t data_ok = ready ? ready & read(data_[row], row) : 0;
            for (uint col = 0; col < sda.size(); ++col) {
                const uint gpio = sda[col];
                const uint32_t bit = 1u << gpio;
                const uint sensor = row * sda.size() + col;
                uint8_t fault = 0;
                if (!(enabled & bit)) {
                    fault = not_configured;
                } else if (!(seen & bit)) {
                    fault = status_failed;
                } else {
                    if (!(ready & bit)) fault |= not_ready;
                    if (overflow & bit) fault |= overflowed;
                    if ((ready & bit) && !(data_ok & bit)) fault |= xyz_failed;
                }
                faults[sensor] = fault;
                if (fault) continue;
                uint8_t *point = values + 6 * sensor;
                for (uint b = 0; b < 6; ++b) point[b] = unpack(b, gpio);
            }
            if (seen != enabled || data_ok != ready) exchange(recovery_[row]);
        }
    }

private:
    uint offset_ = 0, sm_ = 0;
    int tx_ = -1, rx_ = -1;
    pio_sm_config config_{};
    dma_channel_config tx_config_{}, rx_config_{};
    std::array<Wave, scl.size()> recovery_{}, status_{}, data_{};
    std::array<uint32_t, scl.size()> enabled_{};
    std::array<uint32_t, 85> samples_{};

    void reset_sm() {
        pio_sm_init(pio0, sm_, offset_, &config_);
        pio_sm_set_pins_with_mask(pio0, sm_, 0, sda_mask | scl_mask);
        pio_sm_set_pindirs_with_mask(pio0, sm_, scl_mask, sda_mask | scl_mask);
        pio_sm_set_enabled(pio0, sm_, true);
    }

    bool exchange(const Wave &wave) {
        dma_channel_configure(rx_, &rx_config_, samples_.data(), &pio0->rxf[sm_], wave.samples, false);
        dma_channel_configure(tx_, &tx_config_, &pio0->txf[sm_], wave.words.data(), wave.count, false);
        dma_start_channel_mask((1u << tx_) | (1u << rx_));
        const uint32_t start = time_us_32();
        while (dma_channel_is_busy(tx_) || dma_channel_is_busy(rx_)) {
            if (time_us_32() - start >= 5000) {
                dma_channel_abort(tx_);
                dma_channel_abort(rx_);
                reset_sm();
                return false;
            }
            tight_loop_contents();
        }
        return true;
    }

    uint32_t ack(const Wave &wave, uint row, bool reading) const {
        const uint last = wave.samples - 1;
        for (uint i = 0; i < last; ++i) {
            if ((samples_[i] & scl_mask) != (1u << scl[row])) return 0;
        }
        if (samples_[last] & scl_mask) return 0;
        uint32_t released = samples_[0] & samples_[last - 1];
        uint32_t nacks = samples_[9] | samples_[18];
        if (reading) {
            released &= samples_[19] & samples_[last - 2];
            nacks |= samples_[28];
        } else {
            nacks |= samples_[27];
        }
        return sda_mask & released & ~nacks;
    }

    uint32_t read(const Wave &wave, uint row) {
        return exchange(wave) ? ack(wave, row, true) : 0;
    }

    uint8_t unpack(uint byte, uint gpio) const {
        uint8_t value = 0;
        for (uint bit = 0; bit < 8; ++bit) {
            value = (value << 1) | ((samples_[29 + 9 * byte + bit] >> gpio) & 1u);
        }
        return value;
    }
};

// MXF2, slot (u32), elapsed_us (u32), phase (0/1), configured count,
// 54 fault bytes, 54x XYZ (i16), CRC-32 over all preceding bytes.
constexpr size_t header_bytes = 14, fault_bytes = scl.size() * sda.size(), data_bytes = fault_bytes * 6;
constexpr size_t packet_bytes = header_bytes + fault_bytes + data_bytes + 4;
static_assert(scl.size() == heatmap::rows && sda.size() == heatmap::cols);

void write_u32(uint8_t *out, uint32_t value) {
    for (uint i = 0; i < 4; ++i) out[i] = static_cast<uint8_t>(value >> (8 * i));
}

uint32_t crc32(const uint8_t *bytes, size_t size) {
    uint32_t crc = 0xffffffffu;
    for (size_t i = 0; i < size; ++i) {
        crc ^= bytes[i];
        for (uint b = 0; b < 8; ++b) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}
}  // namespace

int main() {
    stdio_init_all();
    screen::start();
    static Matrix matrix;
    const uint count = matrix.configure();
    static heatmap::Samples samples;
    bool running = false;
    uint64_t started = 0, next = 0;
    while (true) {
        // A finite positive timeout lets the USB driver poll once.
        if (stdio_usb_connected()) {
            const int command = getchar_timeout_us(10);
            if (command == 'S') {
                running = true;
                started = next = time_us_64();
            } else if (command == 'X') {
                running = false;
            }
        } else {
            running = false;
        }
        const uint64_t now = time_us_64();
        if (now < next) {
            sleep_us(running ? 300 : 1000);
            continue;
        }
        const uint64_t elapsed = running ? now - started : 0;
        next = running ? started + (elapsed / period_us + 1) * period_us : now + idle_period_us;
        std::array<uint8_t, packet_bytes> packet{'M', 'X', 'F', '2'};
        auto *faults = packet.data() + header_bytes;
        auto *xyz = faults + fault_bytes;
        matrix.scan(faults, xyz);
        samples.update(faults, xyz, time_us_32());
        screen::publish(samples.frame());
        if (!running) continue;
        write_u32(packet.data() + 4, static_cast<uint32_t>(elapsed / period_us));
        write_u32(packet.data() + 8, static_cast<uint32_t>(elapsed));
        packet[12] = elapsed >= baseline_us;
        packet[13] = static_cast<uint8_t>(count);
        write_u32(packet.data() + packet.size() - 4, crc32(packet.data(), packet.size() - 4));
        stdio_put_string(reinterpret_cast<const char *>(packet.data()), packet.size(), false, false);
    }
}
