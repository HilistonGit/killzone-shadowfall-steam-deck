// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>

namespace Vulkan::UiComposition {

enum class Background { None, Copy, Temporal };

// UI composition must not require scene depth/camera or an active FSR context.
constexpr Background Choose(bool scaled, bool ui_draw, bool scene_ready, bool fsr_active) {
    if (!scaled || !ui_draw) {
        return Background::None;
    }
    return scene_ready && fsr_active ? Background::Temporal : Background::Copy;
}

inline bool NativeViewport(float width, float height) {
    return std::abs(std::abs(width) - 1920.0f) < 0.5f &&
           std::abs(std::abs(height) - 1080.0f) < 0.5f;
}

// Scaleform draws, including the first stencil/movie pass. A native-size viewport
// alone also matches every fullscreen post pass when guest targets stay at 1080p.
constexpr bool MovieShader(uint64_t hash) {
    return hash == 0x34e8a281 || hash == 0x81d336ce || hash == 0x09957251 ||
           hash == 0x24042a9b || hash == 0xa400228b;
}

inline std::array<float, 2> Scale(uint32_t guest_width, uint32_t guest_height,
                                uint32_t output_width, uint32_t output_height,
                                bool native_coordinates) {
    return {float(output_width) / float(native_coordinates ? 1920 : guest_width),
            float(output_height) / float(native_coordinates ? 1080 : guest_height)};
}

// Killzone ultrawide: an output wider (or taller) than 16:9 by more than 1% gets the UI in native
// 1920x1080 coordinates (HUD, menus, movies) at one uniform scale, centred: a 16:9 area in the
// middle instead of stretched. Returns {scale x, scale y, offset x, offset y} in output pixels.
inline std::array<float, 4> Fit(uint32_t guest_width, uint32_t guest_height, uint32_t output_width,
                                uint32_t output_height, bool native_coordinates,
                                bool fit_ui = false) {
    const auto scale = Scale(guest_width, guest_height, output_width, output_height, native_coordinates);
    const float aspect = float(output_width) / float(output_height);
    if ((!native_coordinates && !fit_ui) || std::abs(aspect / (16.0f / 9.0f) - 1.0f) <= 0.01f) {
        return {scale[0], scale[1], 0.0f, 0.0f};
    }
    // Fit the same destination rectangle before converting each HUD layer's coordinates.
    const float s = std::min(float(output_width) / 1920.0f, float(output_height) / 1080.0f);
    const float fit_width = 1920.0f * s;
    const float fit_height = 1080.0f * s;
    return {fit_width / float(native_coordinates ? 1920 : guest_width),
            fit_height / float(native_coordinates ? 1080 : guest_height),
            std::round((float(output_width) - fit_width) * 0.5f),
            std::round((float(output_height) - fit_height) * 0.5f)};
}

// The lower HUD strip is emitted as two full-UV quads (36 bytes per vertex).
// Its nominal width is 1024 logical pixels. The game applies the 16:10 aspect
// factor to that width even though composition subsequently fits the strip to 16:9.
inline bool CorrectLowerHudStrip(void* buffer, uint64_t size) {
    constexpr size_t vertex_size = 36;
    constexpr size_t count = 12;
    if (size < vertex_size * count) return false;
    const auto near = [](float value, float target) {
        return std::abs(value - target) < 0.01f;
    };
    constexpr std::array<float, count> x{916, 1837.6f, 1837.6f, 916, 1837.6f, 916,
                                         -20, 901.6f, 901.6f, -20, 901.6f, -20};
    constexpr std::array<float, count> y{952, 952, 1080, 952, 1080, 1080,
                                         952, 952, 1080, 952, 1080, 1080};
    constexpr std::array<float, count> u{0, 1, 1, 0, 1, 0, 1, 0, 0, 1, 0, 1};
    constexpr std::array<float, count> v{0, 0, 1, 0, 1, 1, 0, 0, 1, 0, 1, 1};
    auto* bytes = static_cast<unsigned char*>(buffer);
    for (size_t i = 0; i < count; ++i) {
        std::array<float, 5> vertex;
        std::memcpy(vertex.data(), bytes + i * vertex_size, sizeof(vertex));
        if (!near(vertex[0], x[i]) || vertex[1] != y[i] || vertex[2] != 2.0f ||
            vertex[3] != u[i] || vertex[4] != v[i]) return false;
    }
    for (const size_t i : {1u, 2u, 4u, 7u, 8u, 10u}) {
        const float corrected_x = i < 6 ? 1940.0f : 1004.0f;
        std::memcpy(bytes + i * vertex_size, &corrected_x, sizeof(corrected_x));
    }
    return true;
}

} // namespace Vulkan::UiComposition
