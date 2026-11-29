#include "../heatmap.h"

#include <cassert>

namespace {
using namespace heatmap;
constexpr uint16_t blue = 0x10ec, red = 0xc106;
constexpr unsigned pitch = subdivisions * pixel_scale;

uint16_t pixel(const Plot &plot, unsigned x, unsigned y) {
    Row row;
    plot.draw_row(y, row);
    return row[x];
}

void sample_age_and_faults() {
    Samples samples;
    std::array<uint8_t, probes> faults;
    faults.fill(1);
    faults[0] = 0;
    std::array<uint8_t, probes * 6> raw{0x00, 0x80, 0xff, 0x7f, 0xff, 0xff};
    constexpr uint32_t started = 0xffff0000;
    samples.update(faults.data(), raw.data(), started);
    assert(samples.frame()[0].valid && !samples.frame()[1].valid);
    assert((samples.frame()[0].xyz == std::array<int16_t, 3>{-32768, 32767, -1}));

    faults[0] = not_ready;
    raw[1] = 0;
    samples.update(faults.data(), raw.data(), started + 99'999);
    assert(samples.frame()[0].valid && samples.frame()[0].xyz[0] == -32768);
    samples.update(faults.data(), raw.data(), started + 100'000);
    assert(!samples.frame()[0].valid);

    faults[0] = 0;
    samples.update(faults.data(), raw.data(), 1);
    assert(samples.frame()[0].valid);
    faults[0] = not_ready | (1u << 3);  // Overflow wins over a missed DRDY.
    samples.update(faults.data(), raw.data(), 2);
    assert(!samples.frame()[0].valid);
}

void vector_math_and_layout() {
    static_assert((grid_width - 1) * 30 == (grid_height - 1) * 48);
    Plot plot;
    Frame frame;
    frame.fill({{0, 0, 0}, true});
    frame[0].xyz = {-300, 400, 1200};
    frame[1].xyz = {300, -400, -1200};
    frame.back().xyz = {1300, 0, 0};
    plot.update(frame);
    assert(pixel(plot, plot_x, plot_y) == red);
    assert(pixel(plot, plot_x + pitch / 2, plot_y) == blue);
    assert(pixel(plot, plot_x + pitch, plot_y) == red);
    assert(pixel(plot, plot_x + plot_width - 1, plot_y) == blue);
    assert(pixel(plot, plot_x, plot_y + plot_height - 1) == blue);
    assert(pixel(plot, plot_x + plot_width - 1, plot_y + plot_height - 1) == red);

    frame[1].valid = false;
    plot.update(frame);
    assert(pixel(plot, plot_x, plot_y) == red);
    assert(pixel(plot, plot_x + pitch / 2, plot_y) == no_data_color);
    assert(pixel(plot, plot_x + pitch, plot_y) == no_data_color);
    assert(pixel(plot, plot_x + 2 * pitch, plot_y) == blue);
}

void flat_and_empty() {
    Plot plot;
    Frame frame;
    frame.fill({{-32768, -32768, -32768}, true});
    plot.update(frame);
    const auto flat = pixel(plot, plot_x, plot_y);
    assert(flat != no_data_color);
    assert(pixel(plot, plot_x + plot_width - 1, plot_y + plot_height - 1) == flat);

    plot.update(Frame{});
    assert(pixel(plot, plot_x, plot_y) == no_data_color);
    assert(pixel(plot, plot_x + plot_width - 1, plot_y + plot_height - 1) == no_data_color);
    Row row;
    for (unsigned y = 0; y < screen_height; ++y) plot.draw_row(y, row);
}
}  // namespace

int main() {
    sample_age_and_faults();
    vector_math_and_layout();
    flat_and_empty();
}
