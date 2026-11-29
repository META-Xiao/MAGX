#pragma once

#include "heatmap.h"

namespace screen {
void start();
void publish(const heatmap::Frame &frame);
}  // namespace screen
