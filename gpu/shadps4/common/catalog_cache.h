#pragma once

#include <filesystem>
#include <string_view>

namespace Common::FS {
inline std::filesystem::path CatalogCachePath(const std::filesystem::path& cache,
                                              const char* generation) {
    const std::string_view id = generation ? generation : "";
    if (id.size() != 64 || id.find_first_not_of("0123456789abcdef") != std::string_view::npos)
        return cache;
    return cache / "catalogs" / id;
}
} // namespace Common::FS
