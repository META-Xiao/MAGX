#include "heatmap.h"

#include <algorithm>
#include <cmath>

namespace heatmap {
namespace {
constexpr uint32_t max_sample_age_us = 100'000;
constexpr uint16_t missing = 0xffff;
constexpr unsigned counts_per_ut = 10;  // Same conversion as the USB viewer.
constexpr uint16_t background = 0x1082, text = 0xef7d, muted = 0xa534;
constexpr unsigned bar_y = 201, bar_height = 9;

int16_t signed_le(const uint8_t *p) {
    const int raw = p[0] | (p[1] << 8);
    return static_cast<int16_t>(raw >= 0x8000 ? raw - 0x10000 : raw);
}

uint16_t magnitude(const Frame &frame, unsigned x, unsigned y) {
    const unsigned col = std::min(x / subdivisions, cols - 2);
    const unsigned row = std::min(y / subdivisions, rows - 2);
    const unsigned dx = x - col * subdivisions, dy = y - row * subdivisions;
    const unsigned i = row * cols + col;
    const std::array<unsigned, 4> sites{i, i + 1, i + cols, i + cols + 1};
    const std::array<int, 4> weights{
        static_cast<int>((subdivisions - dx) * (subdivisions - dy)),
        static_cast<int>(dx * (subdivisions - dy)),
        static_cast<int>((subdivisions - dx) * dy), static_cast<int>(dx * dy),
    };
    // Blend XYZ before taking the norm, so fields of opposite direction can cancel.
    std::array<int, 3> xyz{};
    for (unsigned j = 0; j < sites.size(); ++j) {
        if (!weights[j]) continue;
        const Sample &sample = frame[sites[j]];
        if (!sample.valid) return missing;
        for (unsigned a = 0; a < xyz.size(); ++a) xyz[a] += weights[j] * sample.xyz[a];
    }
    const float bx = xyz[0], by = xyz[1], bz = xyz[2];
    return static_cast<uint16_t>(std::sqrt(bx * bx + by * by + bz * bz) /
                                 (subdivisions * subdivisions) + 0.5f);
}

uint16_t color(unsigned index) {
    constexpr uint8_t ramp[][3] = {
        {17, 29, 103}, {20, 87, 190}, {23, 178, 161}, {244, 222, 72},
        {241, 123, 45}, {199, 35, 49},
    };
    constexpr unsigned last = std::size(ramp) - 1;
    const unsigned position = index * last, stop = std::min(position / 255, last - 1);
    const unsigned fraction = position - stop * 255;
    auto blend = [&](unsigned channel) {
        return (ramp[stop][channel] * (255 - fraction) + ramp[stop + 1][channel] * fraction + 127) / 255;
    };
    return ((blend(0) >> 3) << 11) | ((blend(1) >> 2) << 5) | (blend(2) >> 3);
}

// Five-column glyphs for the readout; the low bit is the top pixel.
const uint8_t *glyph(char c) {
    constexpr static char keys[] = "0123456789ABDNOTu|/";
    constexpr static uint8_t columns[][5] = {
        {0x3e, 0x51, 0x49, 0x45, 0x3e}, {0, 0x42, 0x7f, 0x40, 0},
        {0x42, 0x61, 0x51, 0x49, 0x46}, {0x21, 0x41, 0x45, 0x4b, 0x31},
        {0x18, 0x14, 0x12, 0x7f, 0x10}, {0x27, 0x45, 0x45, 0x45, 0x39},
        {0x3c, 0x4a, 0x49, 0x49, 0x30}, {0x01, 0x71, 0x09, 0x05, 0x03},
        {0x36, 0x49, 0x49, 0x49, 0x36}, {0x06, 0x49, 0x49, 0x29, 0x1e},
        {0x7e, 0x11, 0x11, 0x11, 0x7e}, {0x7f, 0x49, 0x49, 0x49, 0x36},
        {0x7f, 0x41, 0x41, 0x22, 0x1c}, {0x7f, 0x02, 0x04, 0x08, 0x7f},
        {0x3e, 0x41, 0x41, 0x41, 0x3e}, {0x01, 0x01, 0x7f, 0x01, 0x01},
        {0x3c, 0x40, 0x40, 0x20, 0x7c}, {0, 0, 0x7f, 0, 0}, {0x20, 0x10, 0x08, 0x04, 0x02},
    };
    static_assert(sizeof(keys) - 1 == std::size(columns));
    for (unsigned i = 0; keys[i]; ++i) if (keys[i] == c) return columns[i];
    return nullptr;
}

void label(Row &out, unsigned y, unsigned x, unsigned top, const char *str,
           unsigned scale, uint16_t ink) {
    if (y < top || y >= top + 7 * scale) return;
    const unsigned bit = 1u << ((y - top) / scale);
    for (; *str; ++str, x += 6 * scale) {
        if (const auto *g = glyph(*str)) {
            for (unsigned c = 0; c < 5; ++c) {
                if (g[c] & bit) std::fill_n(out.begin() + x + c * scale, scale, ink);
            }
        }
    }
}

const char *decimal(char (&buf)[5], unsigned value) {
    unsigned i = 4;
    do {
        buf[--i] = '0' + value % 10;
        value /= 10;
    } while (value);
    return buf + i;
}
}  // namespace

void Samples::update(const uint8_t *faults, const uint8_t *xyz, uint32_t now_us) {
    for (unsigned i = 0; i < probes; ++i, xyz += 6) {
        auto &sample = frame_[i];
        if (!faults[i]) {
            sample = {{signed_le(xyz), signed_le(xyz + 2), signed_le(xyz + 4)}, true};
            last_valid_[i] = now_us;
        } else if (faults[i] != not_ready || now_us - last_valid_[i] >= max_sample_age_us) {
            sample.valid = false;
        }
    }
}

void Plot::update(const Frame &frame) {
    valid_probes_ = std::count_if(frame.begin(), frame.end(), [](const Sample &s) { return s.valid; });
    unsigned lo = missing, hi = 0;
    for (unsigned y = 0; y < grid_height; ++y) {
        for (unsigned x = 0; x < grid_width; ++x) {
            const auto mag = magnitude(frame, x, y);
            field_[y * grid_width + x] = mag;
            if (mag != missing) {
                lo = std::min(lo, unsigned(mag));
                hi = std::max(hi, unsigned(mag));
            }
        }
    }
    low_ut_ = lo == missing ? 0 : lo / counts_per_ut;
    high_ut_ = std::max(low_ut_ + 10u, (hi + counts_per_ut - 1) / counts_per_ut);
}

void Plot::draw_row(unsigned y, Row &out) const {
    out.fill(background);
    label(out, y, plot_x, 13, "|B|", 3, text);
    label(out, y, plot_x + 64, 26, "uT", 1, muted);
    char count[5]{};
    label(out, y, 163, 19, decimal(count, valid_probes_), 2, text);
    label(out, y, 187, 19, "/54", 2, muted);

    if (y >= plot_y && y < plot_y + plot_height) {
        const unsigned low = low_ut_ * counts_per_ut, span = (high_ut_ - low_ut_) * counts_per_ut;
        const auto *line = field_.data() + ((y - plot_y) / pixel_scale) * grid_width;
        for (unsigned x = 0; x < grid_width; ++x) {
            const auto v = line[x];
            const auto ink = v == missing ? no_data_color : color((v - low) * 255u / span);
            std::fill_n(out.begin() + plot_x + x * pixel_scale, pixel_scale, ink);
        }
        if (!valid_probes_) label(out, y, 79, 109, "NO DATA", 2, text);
    }
    if (!valid_probes_) return;
    if (y >= bar_y && y < bar_y + bar_height) {
        for (unsigned x = 0; x < plot_width; ++x) out[plot_x + x] = color(x * 255 / (plot_width - 1));
    }
    char low[5]{}, high[5]{};
    label(out, y, plot_x, 217, decimal(low, low_ut_), 2, text);
    const char *end = decimal(high, high_ut_);
    label(out, y, plot_x + plot_width - (high + 4 - end) * 12, 217, end, 2, text);
}
}  // namespace heatmap
