// SPDX-FileCopyrightText: Copyright 2025-2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "common/elf_info.h"
#include "common/io_file.h"
#include "common/polyfill_thread.h"
#include "common/thread.h"
#include "core/emulator_settings.h"

#include "video_core/cache_storage.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_pipeline_cache.h"

#include <miniz.h>
#include <unordered_set>

#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <fstream>
#include <functional>
#include <future>
#include <memory>
#include <mutex>
#include <queue>

namespace {

std::mutex submit_mutex{};
std::atomic<u32> num_requests{};
std::condition_variable_any request_cv{};
std::queue<std::packaged_task<void()>> req_queue{};
std::mutex m_request{};

mz_zip_archive zip_ar{};
bool ar_is_read_only{true};

} // namespace

namespace Storage {

void ProcessIO(const std::stop_token& stoken) {
    Common::SetCurrentThreadName("shadPS4:PipelineCacheIO");

    while (!stoken.stop_requested()) {
        {
            std::unique_lock lk{submit_mutex};
            Common::CondvarWait(request_cv, lk, stoken, [&] { return num_requests.load(); });
        }

        if (stoken.stop_requested()) {
            break;
        }

        while (num_requests) {
            std::packaged_task<void()> request{};
            {
                std::scoped_lock lock{m_request};
                if (req_queue.empty()) {
                    continue;
                }
                request = std::move(req_queue.front());
                req_queue.pop();
            }

            if (request.valid()) {
                request();
                // packaged_task executes synchronously; its future may belong to Flush().
            }

            --num_requests;
        }
    }
}

constexpr std::string GetBlobFileExtension(BlobType type) {
    switch (type) {
    case BlobType::ShaderMeta: {
        return "meta";
    }
    case BlobType::ShaderBinary: {
        return "spv";
    }
    case BlobType::PipelineKey: {
        return "key";
    }
    case BlobType::ShaderProfile: {
        return "bin";
    }
    default:
        UNREACHABLE();
    }
}

void DataBase::Open() {
    if (opened) {
        return;
    }

    const auto& game_info = Common::ElfInfo::Instance();

    using namespace Common::FS;
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        mz_zip_zero_struct(&zip_ar);

        cache_path = GetUserPath(PathType::CacheDir) /
                     std::filesystem::path{game_info.GameSerial()}.replace_extension(".zip");

        if (!mz_zip_reader_init_file(&zip_ar, cache_path.string().c_str(),
                                     MZ_ZIP_FLAG_READ_ALLOW_WRITING) ||
            !mz_zip_validate_archive(&zip_ar, 0)) {
            LOG_INFO(Render, "Cache archive {} is not found or archive is corrupted",
                     cache_path.string().c_str());
            mz_zip_reader_end(&zip_ar);
            mz_zip_writer_init_file(&zip_ar, cache_path.string().c_str(), 0);
        }
    } else {
        cache_path = GetUserPath(PathType::CacheDir) / game_info.GameSerial();
        if (!std::filesystem::exists(cache_path)) {
            std::filesystem::create_directories(cache_path);
        }
    }

    io_worker = std::jthread{ProcessIO};
    opened = true;
}

// Catalogs contain device-independent recipes/SPIR-V, never another user's driver binaries.
// Exact shader-profile and schema checks still apply: unsupported hardware is not called ready.
bool DataBase::ImportCatalog(std::span<const u8> profile, u32 key_version, u32 shader_version) {
    const char* directory = std::getenv("GOW3_SHADER_CATALOG_DIR");
    if (!directory || !*directory || !opened || EmulatorSettings.IsPipelineCacheArchived()) return false;
    try {
        const std::filesystem::path root{directory};
        const auto manifest_path = root / "catalog.index";
        if (!std::filesystem::is_regular_file(manifest_path) || std::filesystem::file_size(manifest_path) > (32u << 20))
            throw std::runtime_error("missing/oversized catalog manifest");
        std::ifstream file{manifest_path};
        std::string magic, serial, coverage;
        u32 schema{}, stored_key{}, stored_shader{};
        size_t pipeline_count{};
        if (!(file >> magic >> schema >> serial >> stored_key >> stored_shader >> pipeline_count >> coverage) ||
            magic != "KZSF_CATALOG" || schema != 1 || serial != Common::ElfInfo::Instance().GameSerial() ||
            stored_key != key_version || stored_shader != shader_version || coverage != "partial-observed-recipes")
            throw std::runtime_error("catalog game/schema mismatch");
        const auto read = [](const std::filesystem::path& p) {
            if (std::filesystem::is_symlink(p) || !std::filesystem::is_regular_file(p) ||
                std::filesystem::file_size(p) > (16u << 20)) throw std::runtime_error("invalid catalog blob");
            std::ifstream f{p, std::ios::binary};
            return std::vector<u8>{std::istreambuf_iterator<char>{f}, {}};
        };
        const auto catalog_profile = read(root / "profile.bin");
        if (catalog_profile.size() != profile.size() || !std::equal(profile.begin(), profile.end(), catalog_profile.begin()))
            throw std::runtime_error("catalog shader profile unsupported on this device/settings");
        if (std::filesystem::exists(cache_path / "profile.bin") && read(cache_path / "profile.bin") != catalog_profile)
            throw std::runtime_error("local shader profile differs; refusing to merge generations");

        // Validate the entire generation before publishing any blob. Never overwrite conflicting
        // permutation indices: two independently recorded generations can reuse their names.
        std::unordered_set<std::string> names;
        std::vector<std::pair<std::filesystem::path, std::vector<u8>>> missing;
        size_t total = 0, keys = 0;
        std::string name;
        size_t stored_bytes{};
        u32 stored_crc{};
        while (file >> name) {
            if (!(file >> stored_bytes >> stored_crc) || names.size() >= 100000)
                throw std::runtime_error("invalid catalog entry");
            const std::filesystem::path leaf{name};
            const auto ext = leaf.extension();
            if (name.empty() || name.find_first_of("/\\:") != std::string::npos || name == "." || name == ".." ||
                !names.insert(name).second || !(name == "profile.bin" || ext == ".key" || ext == ".meta" || ext == ".spv"))
                throw std::runtime_error("invalid/duplicate catalog filename");
            auto bytes = read(root / leaf);
            total += bytes.size();
            if (total > (512ull << 20) || bytes.size() != stored_bytes ||
                mz_crc32(0, bytes.data(), bytes.size()) != stored_crc)
                throw std::runtime_error("catalog integrity failure");
            keys += ext == ".key";
            const auto target = cache_path / leaf;
            if (std::filesystem::exists(target)) {
                if (read(target) != bytes) throw std::runtime_error("local permutation collision; catalog not merged");
            } else missing.emplace_back(target, std::move(bytes));
        }
        if (!names.contains("profile.bin") || keys == 0 || keys != pipeline_count)
            throw std::runtime_error("incomplete catalog");
        for (const auto& [target, bytes] : missing) {
            auto temporary = target; temporary += ".catalog-tmp";
            { std::ofstream out{temporary, std::ios::binary | std::ios::trunc};
              out.write(reinterpret_cast<const char*>(bytes.data()), bytes.size());
              out.close(); if (!out) throw std::runtime_error("catalog write failed"); }
            std::filesystem::rename(temporary, target);
        }
        std::printf("Shader catalog: accepted %zu pipeline recipes, imported %zu blobs; coverage=%s\n",
                    keys, missing.size(), coverage.c_str());
        return true;
    } catch (const std::exception& e) {
        std::printf("Shader catalog: NOT prepared (%s); using compatible local cache only\n", e.what());
        return false;
    }
}

void DataBase::Flush() {
    if (!IsOpened()) return;
    std::packaged_task<void()> fence{[] {}};
    auto completed = fence.get_future();
    {
        std::scoped_lock lock{m_request};
        req_queue.emplace(std::move(fence));
    }
    {
        std::scoped_lock lock{submit_mutex};
        ++num_requests;
        request_cv.notify_one();
    }
    completed.get();
}

void DataBase::Close() {
    if (!IsOpened()) {
        return;
    }

    Flush();
    io_worker.request_stop();
    io_worker.join();

    if (EmulatorSettings.IsPipelineCacheArchived()) {
        mz_zip_writer_finalize_archive(&zip_ar);
        mz_zip_writer_end(&zip_ar);
    }

    opened = false;
    LOG_INFO(Render, "Cache dumped");
}

template <typename T>
bool WriteVector(const BlobType type, std::filesystem::path&& path_, std::vector<T>&& v) {
    {
        auto request = std::packaged_task<void()>{[=]() {
            auto path{path_};
            path.replace_extension(GetBlobFileExtension(type));
            if (EmulatorSettings.IsPipelineCacheArchived()) {
                ASSERT_MSG(!ar_is_read_only,
                           "The archive is read-only. Did you forget to call `FinishPreload`?");
                if (!mz_zip_writer_add_mem(&zip_ar, path.string().c_str(), v.data(),
                                           v.size() * sizeof(T), MZ_BEST_COMPRESSION)) {
                    LOG_ERROR(Render, "Failed to add {} to the archive", path.string().c_str());
                }
            } else {
                // gow3: write beside and rename into place, so a game that ends during the
                // write (the queue is not drained at exit) never leaves a truncated blob that
                // the next start would load.
                using namespace Common::FS;
                auto temp{path};
                temp += ".tmp";
                {
                    const auto file = IOFile{temp, FileAccessMode::Create};
                    if (!file.IsOpen() || file.Write(v) != v.size()) {
                        return;
                    }
                }
                std::error_code error;
                std::filesystem::rename(temp, path, error);
            }
        }};
        std::scoped_lock lock{m_request};
        req_queue.emplace(std::move(request));
    }

    std::scoped_lock lk{submit_mutex};
    ++num_requests;
    request_cv.notify_one();
    return true;
}

template <typename T>
void LoadVector(BlobType type, std::filesystem::path& path, std::vector<T>& v) {
    using namespace Common::FS;
    path.replace_extension(GetBlobFileExtension(type));
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        int index{-1};
        index = mz_zip_reader_locate_file(&zip_ar, path.string().c_str(), nullptr, 0);
        if (index < 0) {
            LOG_WARNING(Render, "File {} is not found in the archive", path.string().c_str());
            return;
        }
        mz_zip_archive_file_stat stat{};
        mz_zip_reader_file_stat(&zip_ar, index, &stat);
        v.resize(stat.m_uncomp_size / sizeof(T));
        mz_zip_reader_extract_to_mem(&zip_ar, index, v.data(), stat.m_uncomp_size, 0);
    } else {
        const auto file = IOFile{path, FileAccessMode::Read};
        v.resize(file.GetSize() / sizeof(T));
        file.Read(v);
    }
}

bool DataBase::Save(BlobType type, const std::string& name, std::vector<u8>&& data) {
    if (!opened) {
        return false;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return WriteVector(type, std::move(path), std::move(data));
}

bool DataBase::Save(BlobType type, const std::string& name, std::vector<u32>&& data) {
    if (!opened) {
        return false;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return WriteVector(type, std::move(path), std::move(data));
}

void DataBase::Load(BlobType type, const std::string& name, std::vector<u8>& data) {
    if (!opened) {
        return;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return LoadVector(type, path, data);
}

void DataBase::Load(BlobType type, const std::string& name, std::vector<u32>& data) {
    if (!opened) {
        return;
    }

    auto path = EmulatorSettings.IsPipelineCacheArchived() ? std::filesystem::path{name}
                                                           : cache_path / name;
    return LoadVector(type, path, data);
}

size_t DataBase::CountBlobs(BlobType type) {
    const auto& ext = GetBlobFileExtension(type);
    size_t count = 0;
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        const auto num_files = mz_zip_reader_get_num_files(&zip_ar);
        for (int index = 0; index < num_files; ++index) {
            std::array<char, MZ_ZIP_MAX_ARCHIVE_FILENAME_SIZE> file_name{};
            mz_zip_reader_get_filename(&zip_ar, index, file_name.data(), file_name.size());
            count += std::string{file_name.data()}.ends_with(ext);
        }
        return count;
    }
    std::error_code error;
    for (const auto& entry : std::filesystem::directory_iterator{cache_path, error}) {
        count += entry.path().extension().string().ends_with(ext);
    }
    return count;
}

bool DataBase::ConcurrentReads() const {
    return !EmulatorSettings.IsPipelineCacheArchived();
}

void DataBase::ForEachBlob(BlobType type, const std::function<void(std::vector<u8>&& data)>& func,
                           const std::function<bool()>& stop) {
    ForEachNamedBlob(
        type, [&](std::string_view, std::vector<u8>&& data) { func(std::move(data)); }, stop);
}

void DataBase::ForEachNamedBlob(
    BlobType type, const std::function<void(std::string_view name, std::vector<u8>&& data)>& func,
    const std::function<bool()>& stop) {
    const auto& ext = GetBlobFileExtension(type);
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        const auto num_files = mz_zip_reader_get_num_files(&zip_ar);
        for (int index = 0; index < num_files; ++index) {
            std::array<char, MZ_ZIP_MAX_ARCHIVE_FILENAME_SIZE> file_name{};
            file_name.fill(0);
            mz_zip_reader_get_filename(&zip_ar, index, file_name.data(), file_name.size());
            if (std::string{file_name.data()}.ends_with(ext)) {
                mz_zip_archive_file_stat stat{};
                mz_zip_reader_file_stat(&zip_ar, index, &stat);
                std::vector<u8> data(stat.m_uncomp_size);
                mz_zip_reader_extract_to_mem(&zip_ar, index, data.data(), data.size(), 0);
                const std::string_view name{file_name.data()};
                func(name.substr(0, name.size() - ext.size() - 1), std::move(data));
            }
        }
    } else {
        for (const auto& file_name : std::filesystem::directory_iterator{cache_path}) {
            if (stop && stop()) {
                return;
            }
            if (file_name.path().extension().string().ends_with(ext)) {
                using namespace Common::FS;
                const auto& file = IOFile{file_name, FileAccessMode::Read};
                if (file.IsOpen()) {
                    std::vector<u8> data(file.GetSize());
                    file.Read(data);
                    func(file_name.path().stem().string(), std::move(data));
                }
            }
        }
    }
}

void DataBase::ForEachBlobName(BlobType type,
                               const std::function<void(std::string_view name)>& func) {
    const auto ext = "." + GetBlobFileExtension(type);
    const auto visit = [&](std::string_view name) {
        if (name.ends_with(ext)) {
            func(name.substr(0, name.size() - ext.size()));
        }
    };
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        const auto num_files = mz_zip_reader_get_num_files(&zip_ar);
        for (int index = 0; index < num_files; ++index) {
            std::array<char, MZ_ZIP_MAX_ARCHIVE_FILENAME_SIZE> file_name{};
            mz_zip_reader_get_filename(&zip_ar, index, file_name.data(), file_name.size());
            visit(file_name.data());
        }
        return;
    }
    std::error_code error;
    for (const auto& entry : std::filesystem::directory_iterator{cache_path, error}) {
        visit(entry.path().filename().string());
    }
}

void DataBase::StartPrefetch() {
    if (!opened || EmulatorSettings.IsPipelineCacheArchived() || !prefetch_threads.empty()) {
        return;
    }
    auto files = std::make_shared<std::vector<std::filesystem::path>>();
    std::vector<std::filesystem::path> shaders;
    const auto key_ext = "." + GetBlobFileExtension(BlobType::PipelineKey);
    const auto spv_ext = "." + GetBlobFileExtension(BlobType::ShaderBinary);
    const auto meta_ext = "." + GetBlobFileExtension(BlobType::ShaderMeta);
    u64 bytes = 0;
    std::error_code error;
    for (const auto& entry : std::filesystem::directory_iterator{cache_path, error}) {
        const auto ext = entry.path().extension().string();
        if (ext == key_ext) {
            files->push_back(entry.path());
        } else if (ext == spv_ext || ext == meta_ext) {
            shaders.push_back(entry.path());
        } else {
            continue;
        }
        bytes += entry.file_size(error);
    }
    // The keys first: the warm-up walks them in this order and loads shaders as they need.
    files->insert(files->end(), shaders.begin(), shaders.end());
    if (files->empty()) {
        return;
    }
    const u32 threads = std::clamp(std::thread::hardware_concurrency() / 2, 2u, 8u);
    std::printf("Pipeline cache: prefetching %zu files (%.0f MiB) on %u threads\n", files->size(),
                bytes / 1048576.0, threads);
    auto next = std::make_shared<std::atomic<size_t>>(0);
    for (u32 i = 0; i < threads; ++i) {
        prefetch_threads.emplace_back([files, next](std::stop_token token) {
            Common::SetCurrentThreadName("shadPS4:PipelineCachePrefetch");
            std::vector<char> buffer(1 << 18);
            for (size_t index; !token.stop_requested() && (index = (*next)++) < files->size();) {
                std::ifstream file{(*files)[index], std::ios::binary};
                while (file.read(buffer.data(), buffer.size())) {
                }
            }
        });
    }
}

void DataBase::StopPrefetch() {
    for (auto& thread : prefetch_threads) {
        thread.request_stop();
    }
    prefetch_threads.clear(); // jthread joins
}

void DataBase::Remove(BlobType type, std::string_view name) {
    if (!opened || EmulatorSettings.IsPipelineCacheArchived()) {
        return;
    }
    std::error_code ec;
    std::filesystem::remove(cache_path / (std::string{name} + "." + GetBlobFileExtension(type)), ec);
}

void DataBase::Clear() {
    if (!opened || EmulatorSettings.IsPipelineCacheArchived()) {
        return;
    }
    std::error_code ec;
    u64 removed = 0;
    for (const auto& entry : std::filesystem::directory_iterator(cache_path, ec)) {
        if (entry.is_regular_file(ec) && std::filesystem::remove(entry.path(), ec)) {
            ++removed;
        }
    }
    LOG_WARNING(Render, "Pipeline cache cleared ({} files): it is rebuilt for this build", removed);
}

void DataBase::FinishPreload() {
    if (EmulatorSettings.IsPipelineCacheArchived()) {
        mz_zip_writer_init_from_reader(&zip_ar, cache_path.string().c_str());
        ar_is_read_only = false;
    }
}

} // namespace Storage

