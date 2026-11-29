#pragma once

#include <array>
#include <cstdint>

namespace heatmap {
constexpr unsigned cols = 9, rows = 6, probes = cols * rows;
constexpr uint8_t not_ready = 1u << 2;  // MXF2 fault bit.

struct Sample {
    std::array<int16_t, 3> xyz{};
    bool valid = false;
};
using Frame = std::array<Sample, probes>;

class Samples {
public:
    void update(const uint8_t *faults, const uint8_t *xyz, uint32_t now_us);
    const Frame &frame() const { return frame_; }

private:
    Frame frame_{};
    std::array<uint32_t, probes> last_valid_{};
};

constexpr unsigned screen_width = 240, screen_height = 240;
constexpr unsigned subdivisions = 14, pixel_scale = 2;
constexpr unsigned grid_width = (cols - 1) * subdivisions + 1;
constexpr unsigned grid_height = (rows - 1) * subdivisions + 1;
constexpr unsigned plot_width = grid_width * pixel_scale, plot_height = grid_height * pixel_scale;
constexpr unsigned plot_x = (screen_width - plot_width) / 2, plot_y = 45;
constexpr uint16_t no_data_color = 0x2965;
using Row = std::array<uint16_t, screen_width>;

class Plot {
public:
    void update(const Frame &frame);
    void draw_row(unsigned y, Row &out) const;

private:
    // Magnitudes rounded to 0.1 uT. The largest signed XYZ triple fits below 65535.
    std::array<uint16_t, grid_width * grid_height> field_{};
    uint16_t low_ut_ = 0, high_ut_ = 10;
    unsigned valid_probes_ = 0;
};
}  // namespace heatmap
